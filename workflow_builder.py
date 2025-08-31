# workflow_builder.py
# Builds a GitHub Actions workflow YAML for packaging a DCS mod.
# - Tag-triggered workflow
# - Optional: submodules verification, Git LFS
# - Optional: build with CMake OR Visual Studio .sln (mutually exclusive)
# - Robust staging with robocopy (/XD + absolute/normalized excludes)
# - Main mod zipped once (root is MOD_FOLDER_NAME)
# - Optional livery packs: split into multiple zips <= ~1.9GB each
# - Release attaches each livery pack as a SEPARATE asset (not one bundle)

from textwrap import dedent
from config_defaults import INDENT_STEPS


def pwsh_array(items):
    """Render a Python list of strings as a PowerShell array literal."""
    if not items:
        return "@()"
    inner = "\n".join(f'  "{s}"' for s in items)
    return "@(\n" + inner + "\n)"


def block(text: str) -> str:
    return dedent(text).strip("\n") + "\n"


def indent_block(text: str, pad: str) -> str:
    return "\n".join((pad + line if line.strip() else line) for line in text.splitlines())


# ------------------------
# Step builders
# ------------------------

def make_checkout_step(include_submodules: bool) -> str:
    lines = [
        "- name: Checkout (with submodules)",
        "  uses: actions/checkout@v4",
        "  with:",
        "    fetch-depth: 0",
    ]
    if include_submodules:
        lines.append("    submodules: recursive")
    return block("\n".join(lines))


def make_lfs_step() -> str:
    return block("""
    - name: Setup Git LFS
      run: |
        git lfs install --local
        git lfs fetch --all
        git lfs checkout
    """)


def make_verify_submodules_step() -> str:
    return block("""
    - name: Verify submodules (pinned SHAs)
      shell: pwsh
      run: |
        $ErrorActionPreference = 'Stop'
        Write-Host "Submodule status (pinned SHAs):"
        git submodule status --recursive
        $bad = git submodule status --recursive | Select-String '^[\\-+U]'
        if ($bad) { Write-Error "Submodule not clean:`n$bad" }
    """)


def make_cmake_step() -> str:
    return block("""
    - name: Build with CMake
      shell: pwsh
      run: |
        $ErrorActionPreference = 'Stop'
        $root = "${{ github.workspace }}"
        $cmakeFile = Join-Path $root "CMakeLists.txt"
        if (!(Test-Path $cmakeFile)) {
          Write-Error "CMakeLists.txt not found in repo root. Add one or uncheck 'CMAKE Exporter'."
          exit 1
        }

        $buildDir = Join-Path $root "build"
        New-Item -ItemType Directory -Force -Path $buildDir | Out-Null

        $presets = Join-Path $root "CMakePresets.json"
        if (Test-Path $presets) {
          Write-Host "CMakePresets.json detected. Listing presets..."
          cmake --list-presets
          $preferred = @("release","Release","relwithdebinfo","RelWithDebInfo","default","ci","build")
          $chosen = $null
          foreach ($p in $preferred) {
            $out = cmake --list-presets | Select-String ("^\\s+" + [regex]::Escape($p) + "\\b")
            if ($out) { $chosen = $p; break }
          }
          if ($chosen) {
            Write-Host "Using CMake preset: $chosen"
            cmake --preset $chosen
            cmake --build --preset $chosen
          } else {
            Write-Host "No preferred preset found; falling back to manual configure/build."
            cmake -S "$root" -B "$buildDir" -G "Visual Studio 17 2022" -A x64 -DCMAKE_BUILD_TYPE=Release
            cmake --build "$buildDir" --config Release
          }
        } else {
          Write-Host "No CMakePresets.json; using Visual Studio 2022 generator."
          cmake -S "$root" -B "$buildDir" -G "Visual Studio 17 2022" -A x64 -DCMAKE_BUILD_TYPE=Release
          cmake --build "$buildDir" --config Release
        }
    """)


def make_sln_step(sln_rel_path: str) -> str:
    sln_literal = sln_rel_path.replace('"', '\\"')
    return block(f"""
    - name: Build Visual Studio solution (.sln)
      shell: pwsh
      run: |
        $ErrorActionPreference = 'Stop'
        $root = "${{{{ github.workspace }}}}"
        $slnRel = "{sln_literal}"
        if ([string]::IsNullOrWhiteSpace($slnRel)) {{
          Write-Error "'.sln path' is empty. Provide a relative path to your .sln file."
          exit 1
        }}
        $sln = Join-Path $root $slnRel
        if (!(Test-Path $sln)) {{
          Write-Error "Solution not found at: $sln"
          exit 1
        }}

        $msbuild = $null
        # NOTE: plain PowerShell env var, not a GitHub expression:
        $vswhere = Join-Path ${{env:ProgramFiles(x86)}} "Microsoft Visual Studio\\Installer\\vswhere.exe"
        if (Test-Path $vswhere) {{
          $msbuild = & $vswhere -latest -requires Microsoft.Component.MSBuild -find "MSBuild\\**\\Bin\\MSBuild.exe" | Select-Object -First 1
        }}
        if (-not $msbuild) {{
          $msbuild = "msbuild"
        }}

        Write-Host "Building $sln with MSBuild: $msbuild"
        & $msbuild $sln /m /p:Configuration=Release /p:Platform="x64"
        if ($LASTEXITCODE -ne 0) {{
          Write-Error "MSBuild failed with exit code $LASTEXITCODE"
          exit $LASTEXITCODE
        }}
    """)


def make_stage_step(xd_psarray: str, xf_psarray: str) -> str:
    # Robust excludes: normalize slashes, also add absolute repo-joined paths so /XD matches.
    return block(f"""
    - name: Stage clean copy (robocopy w/ proper exit handling)
      shell: pwsh
      run: |
        $ErrorActionPreference = 'Stop'

        $repo     = "${{{{ github.workspace }}}}"
        $stage    = Join-Path $env:RUNNER_TEMP "stage"
        $stageMod = Join-Path $stage "${{{{ env.MOD_FOLDER_NAME }}}}"
        New-Item -ItemType Directory -Force -Path $stageMod | Out-Null

        # Raw excludes from generator
        $excludeDirsRaw  = {xd_psarray.replace(chr(10), chr(10)+'        ')}
        $excludeFiles    = {xf_psarray.replace(chr(10), chr(10)+'        ')}

        # Normalize directory excludes and add absolute forms
        $excludeDirs = @()
        foreach ($d in $excludeDirsRaw) {{
          if ([string]::IsNullOrWhiteSpace($d)) {{ continue }}
          $excludeDirs += $d
          if ($d -match '[\\\\/]' ) {{
            $norm = $d -replace '/', '\\\\'
            $excludeDirs += $norm
            try {{
              $abs  = Join-Path $repo $norm
              $excludeDirs += $abs
            }} catch {{ }}
          }}
        }}
        $excludeDirs = $excludeDirs | Select-Object -Unique

        Write-Host "Excluding directories:"
        $excludeDirs | ForEach-Object {{ Write-Host "  - $_" }}
        Write-Host "Excluding files:"
        $excludeFiles | ForEach-Object {{ Write-Host "  - $_" }}

        # Build robocopy args
        $args = @($repo, $stageMod, "/E", "/NFL", "/NDL", "/NP", "/R:1", "/W:1")
        if ($excludeDirs.Count -gt 0)  {{ $args += @("/XD") + $excludeDirs }}
        if ($excludeFiles.Count -gt 0) {{ $args += @("/XF") + $excludeFiles }}

        robocopy @args
        $rc = $LASTEXITCODE
        if ($rc -ge 8) {{ Write-Error "ROBOCOPY failed with code $rc"; exit $rc }}
        Write-Host "ROBOCOPY exit code $rc treated as success."
        $global:LASTEXITCODE = 0

        # Remove any nested VCS bits
        Get-ChildItem -Path $stageMod -Recurse -Force -Directory -Filter ".git" -ErrorAction SilentlyContinue |
          Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
        Get-ChildItem -Path $stageMod -Recurse -Force -File -ErrorAction SilentlyContinue |
          Where-Object {{ $_.Name -like ".git*" -or $_.Name -in @(".gitattributes",".gitmodules",".gitignore") }} |
          Remove-Item -Force -ErrorAction SilentlyContinue

        # Version file
        $version = if ("${{{{ github.ref_type }}}}" -eq "tag") {{ "${{{{ github.ref_name }}}}" }} else {{ "build-${{{{ github.run_number }}}}" }}
        Set-Content -Path (Join-Path $stageMod "version.txt") -Value $version -Encoding UTF8

        "STAGE_ROOT=$stage"   | Out-File -FilePath $env:GITHUB_ENV -Append
        "STAGE_MOD=$stageMod" | Out-File -FilePath $env:GITHUB_ENV -Append
        "VERSION=$version"    | Out-File -FilePath $env:GITHUB_ENV -Append
    """)


def make_zip_step() -> str:
    # Single mod zip (your mod is ~1GB; no need to split)
    return block("""
    - name: Create Mod ZIP (single file; mod root folder preserved)
      shell: pwsh
      run: |
        $baseRaw = "${{ env.ZIP_BASENAME }}"
        $verRaw  = $env:VERSION
        $safeBase = ($baseRaw -replace '[^0-9A-Za-z\\-]+','_').Trim('_')
        $safeVer  = ($verRaw  -replace '[^0-9A-Za-z\\.\\-]+','_').Trim('_')
        $zipName = "$safeBase-$safeVer.zip"
        $zipPath = Join-Path "${{ github.workspace }}" $zipName
        if (Test-Path $zipPath) { Remove-Item $zipPath -Force }

        Push-Location "$env:STAGE_ROOT"
        Compress-Archive -Path "${{ env.MOD_FOLDER_NAME }}" -DestinationPath $zipPath -Force
        Pop-Location

        "ZIP_PATH=$zipPath" | Out-File -FilePath $env:GITHUB_ENV -Append
        Write-Host "Created $zipPath"
    """)


def make_livery_zip_step(src_rel: str, dest_inside_zip: str) -> str:
    # Packs livery subfolders into multiple zips <= ~1.9GB each (Pack1, Pack2, ...).
    # Layout inside each zip: <dest_inside_zip>/<liveryName>/...
    src_literal = src_rel.replace('"', '\\"')
    dest_literal = dest_inside_zip.strip().replace("\\", "/").strip("/")
    if not dest_literal:
        dest_literal = "Liveries"  # sensible default if left blank

    return block(f"""
    - name: Create Livery ZIP packs (<= ~1.9GB each)
      shell: pwsh
      run: |
        $ErrorActionPreference = 'Stop'

        $root = "${{{{ github.workspace }}}}"
        $srcRel = "{src_literal}"
        $src = Join-Path $root $srcRel
        if (!(Test-Path $src)) {{
          Write-Error "Livery source folder not found: $src"
          exit 1
        }}

        # Safe base/version
        $baseRaw = "${{{{ env.ZIP_BASENAME }}}}"
        $verRaw  = $env:VERSION
        $safeBase = ($baseRaw -replace '[^0-9A-Za-z\\-]+','_').Trim('_')
        $safeVer  = ($verRaw  -replace '[^0-9A-Za-z\\.\\-]+','_').Trim('_')

        # Limit per zip (buffer under GitHub 2GB asset cap)
        $limitBytes = [int64](1900MB)  # ~1.9 GB

        # Enumerate immediate subfolders (each livery)
        $liveryDirs = Get-ChildItem -Path $src -Directory | Sort-Object Name
        if (-not $liveryDirs) {{
          Write-Error "No livery subfolders found in $src"
          exit 1
        }}

        # Compute sizes of each livery folder (recursive)
        $items = @()
        foreach ($d in $liveryDirs) {{
          $size = (Get-ChildItem -Path $d.FullName -Recurse -File -ErrorAction SilentlyContinue | Measure-Object -Sum Length).Sum
          if (-not $size) {{ $size = 0 }}
          $items += [PSCustomObject]@{{ Name=$d.Name; FullName=$d.FullName; Size=[int64]$size }}
        }}

        # Greedy packer: fill up packs under limit
        $packs = @()
        $current = @(); $curSize = 0L
        foreach ($it in $items) {{
          if ($current.Count -eq 0) {{
            $current = @($it); $curSize = $it.Size
            continue
          }}
          if (($curSize + $it.Size) -gt $limitBytes) {{
            $packs += ,@($current)
            $current = @($it); $curSize = $it.Size
          }} else {{
            $current += $it; $curSize += $it.Size
          }}
        }}
        if ($current.Count -gt 0) {{ $packs += ,@($current) }}

        # Stage + zip per pack
        $created = @()
        for ($i = 0; $i -lt $packs.Count; $i++) {{
          $packNum = $i + 1
          $stageLiv = Join-Path $env:RUNNER_TEMP ("stage_livery_" + $packNum)
          if (Test-Path $stageLiv) {{ Remove-Item $stageLiv -Recurse -Force }}
          New-Item -ItemType Directory -Force -Path $stageLiv | Out-Null

          $destInside = "{dest_literal}".Replace("/", [io.path]::DirectorySeparatorChar)
          $destRoot = Join-Path $stageLiv $destInside
          New-Item -ItemType Directory -Force -Path $destRoot | Out-Null

          foreach ($it in $packs[$i]) {{
            $target = Join-Path $destRoot $it.Name
            New-Item -ItemType Directory -Force -Path $target | Out-Null
            # Copy each livery folder into <destInside>/<liveryName>
            $args = @($it.FullName, $target, "/E", "/NFL", "/NDL", "/NP", "/R:1", "/W:1")
            robocopy @args | Out-Null
            $rc = $LASTEXITCODE
            if ($rc -ge 8) {{ Write-Error "ROBOCOPY failed with code $rc while copying $($it.Name)"; exit $rc }}
            $global:LASTEXITCODE = 0
          }}

          $zipName = "$safeBase-livery-$safeVer-Pack$packNum.zip"
          $zipPath = Join-Path $root $zipName
          if (Test-Path $zipPath) {{ Remove-Item $zipPath -Force }}

          Push-Location $stageLiv
          Compress-Archive -Path "*" -DestinationPath $zipPath -Force
          Pop-Location

          $created += $zipPath
          Write-Host "Created livery pack: $zipPath"
        }}

        # Save a glob for artifacts and a concrete list for release assets
        if ($created.Count -gt 0) {{
          $glob = Join-Path $root ("$safeBase-livery-$safeVer-Pack*.zip")
          "LIVERY_GLOB=$glob" | Out-File -FilePath $env:GITHUB_ENV -Append

          $list = ($created -join "`n")
          Add-Content $env:GITHUB_ENV "LIVERY_FILES<<EOF`n$list`nEOF"
        }} else {{
          "LIVERY_GLOB="  | Out-File -FilePath $env:GITHUB_ENV -Append
          "LIVERY_FILES=" | Out-File -FilePath $env:GITHUB_ENV -Append
        }}
    """)


def make_upload_mod_artifact() -> str:
    return block("""
    - name: Upload mod artifact
      uses: actions/upload-artifact@v4
      with:
        name: "${{ env.ZIP_BASENAME }} ${{ env.VERSION }}"
        path: ${{ env.ZIP_PATH }}
        if-no-files-found: error
        retention-days: 14
    """)


def make_upload_livery_artifacts() -> str:
    # Artifact UI will bundle multiple files into one downloadable zip; that's OK.
    return block("""
    - name: Upload livery artifacts (all packs)
      if: env.LIVERY_GLOB != ''
      uses: actions/upload-artifact@v4
      with:
        name: "${{ env.ZIP_BASENAME }} ${{ env.VERSION }} (Liveries)"
        path: ${{ env.LIVERY_GLOB }}
        if-no-files-found: error
        retention-days: 14
    """)


def make_release_step() -> str:
    # Use a concrete list for livery packs so each is uploaded as a separate Release asset.
    # Mod stays a single file via ZIP_PATH.
    return block("""
    - name: Create GitHub Release (tag runs)
      if: startsWith(github.ref, 'refs/tags/')
      uses: softprops/action-gh-release@v2
      with:
        files: |
          ${{ env.ZIP_PATH }}
          ${{ env.LIVERY_FILES }}
        generate_release_notes: true
        name: "${{ env.ZIP_BASENAME }} ${{ env.VERSION }}"
      env:
        GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
    """)


# ------------------------
# Full YAML builder
# ------------------------

def build_yaml(cfg):
    # Header & job env
    lines = [
        f"name: {cfg['workflow_name']}",
        "",
        "on:",
        "  push:",
        "    tags:",
        f"      - '{cfg['tag_pattern']}'",
        "",
        "permissions:",
        "  contents: write",
        "",
        "jobs:",
        "  package:",
        f"    runs-on: {cfg['runs_on']}",
        "",
        "    env:",
        f"      MOD_FOLDER_NAME: \"{cfg['mod_folder_name']}\"",
        f"      ZIP_BASENAME: \"{cfg['zip_basename']}\"",
        "      LIVERY_GLOB: \"\"",   # glob for artifacts
        "      LIVERY_FILES: \"\"", # newline-separated list for Release assets
        "",
        "    steps:",
    ]
    header = "\n".join(lines) + "\n"

    # Mutually exclusive CMake / SLN
    use_cmake = bool(cfg.get("cmake_exporter"))
    use_sln   = bool(cfg.get("use_sln"))
    if use_cmake and use_sln:
        use_cmake = False  # prefer .sln defensively

    # Excludes (auto-add livery root if enabled)
    # Excludes (auto-add 'Liveries' if livery packing is enabled)
    exclude_dirs_effective = list(cfg["exclude_dirs"])
    if cfg.get("livery_enabled"):
        if "Liveries" not in exclude_dirs_effective:
            exclude_dirs_effective.append("Liveries")


    xd = pwsh_array(exclude_dirs_effective)
    xf = pwsh_array(cfg["exclude_files"])

    # Assemble steps
    steps = []
    steps.append(make_checkout_step(cfg["include_submodules"]))
    if cfg["use_lfs"]:
        steps.append(make_lfs_step())
    if cfg["verify_submodules"]:
        steps.append(make_verify_submodules_step())
    if use_sln:
        steps.append(make_sln_step(cfg.get("sln_path", "").strip()))
    elif use_cmake:
        steps.append(make_cmake_step())

    steps.append(make_stage_step(xd, xf))
    steps.append(make_zip_step())

    # Optional liveries (multi-pack)
    if cfg.get("livery_enabled") and cfg.get("livery_src"):
        steps.append(make_livery_zip_step(cfg["livery_src"], cfg.get("livery_zip_path", "")))
        steps.append(make_upload_livery_artifacts())

    steps.append(make_upload_mod_artifact())
    steps.append(make_release_step())

    body = "\n".join(indent_block(s, INDENT_STEPS) for s in steps)
    return header + body
