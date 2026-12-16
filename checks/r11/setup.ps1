# Separate build, database and object storage. R11_APP points at an already installed build with identical locks.
$ErrorActionPreference='Stop'
$home11=[IO.Path]::GetFullPath($env:R11_HOME)
$source=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$installed=[IO.Path]::GetFullPath($env:R11_APP)
if ($home11 -eq $source -or $home11 -eq $installed) {throw 'Use a separate experiment directory'}
$env:PG_LOCAL_PORT='55435'
foreach ($dir in @('scripts','st_builder_backend','checks','out','logs','private','cad','trials')) {
    New-Item -ItemType Directory -Path (Join-Path $home11 $dir) -Force|Out-Null
}
foreach($dir in @('st_builder_backend','checks/step')) {
    if ((Get-FileHash -LiteralPath "$source/$dir/package-lock.json").Hash -ne (Get-FileHash -LiteralPath "$installed/$dir/package-lock.json").Hash) {throw 'Lock mismatch'}
    New-Item -ItemType Directory -Force -Path "$home11/$dir"|Out-Null
    if(!(Test-Path -LiteralPath "$home11/$dir/node_modules")){
        New-Item -ItemType Junction -Path "$home11/$dir/node_modules" -Target "$installed/$dir/node_modules"|Out-Null
    }
}
foreach($rel in @('scripts/local.mjs','checks/step/convert.mjs','checks/step/config.json','checks/step/package-lock.json',
                  'st_builder_backend/package.json','st_builder_backend/tsconfig.json','st_builder_backend/tsconfig.build.json','st_builder_backend/nest-cli.json')){
    Copy-Item -LiteralPath "$source/$rel" -Destination "$home11/$rel"
}
foreach($rel in @('st_builder_backend/src','st_builder_backend/prisma','checks/engineering','checks/r11')){
    Get-ChildItem -File -Recurse -LiteralPath "$source/$rel" |Where-Object {$_.FullName -notmatch '__pycache__'} |ForEach-Object {
        $name=$_.FullName.Substring($source.Length+1)
        $dest=Join-Path $home11 $name
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dest))|Out-Null
        Copy-Item -LiteralPath $_.FullName -Destination $dest
    }
}
Set-Location $home11
node scripts/local.mjs db
if($LASTEXITCODE){throw 'Separate PG cluster failed'}
$pw=(Get-Content '.local/secrets.json' -Raw|ConvertFrom-Json).db
$env:DATABASE_URL="postgresql://st_local:$pw@127.0.0.1:55435/st_builder_r0?schema=public"
Set-Location st_builder_backend
node node_modules/prisma/build/index.js migrate deploy
if($LASTEXITCODE){throw 'Migrations failed'}
node node_modules/@nestjs/cli/bin/nest.js build
if($LASTEXITCODE){throw 'Build failed'}
Write-Output 'R11 compiled. Dedicated PostgreSQL cluster on 55435.'
