param(
    [string]$Game = 'I:\Spiele\STAR WARS Battlefront\starwarsbattlefront.exe',
    [string]$Frosty = 'C:\Arbeit\FrostyToolsuite\release\FrostyEditor'
)
$ErrorActionPreference = 'Stop'
$outputDir = Join-Path (Split-Path $PSScriptRoot) 'blender/swbf/patrol/motion'
[IO.Directory]::CreateDirectory($outputDir) | Out-Null
$source = @"
using System;
using System.IO;
using System.Reflection;
using FrostySdk.Managers;
using MeshSetPlugin.Resources;
class ExtractWalk {
    [STAThread] static int Main(string[] args) {
        var sdk = Path.GetDirectoryName(typeof(AssetManager).Assembly.Location);
        Directory.SetCurrentDirectory(sdk);
        var loader = Assembly.LoadFrom(Path.Combine(sdk,"FrostyLods.exe")).GetType("Program");
        var flags = BindingFlags.NonPublic | BindingFlags.Static;
        var resolver = (ResolveEventHandler)Delegate.CreateDelegate(typeof(ResolveEventHandler), loader.GetMethod("Resolve",flags));
        AppDomain.CurrentDomain.AssemblyResolve += resolver;
        var am = (AssetManager)loader.GetMethod("Load",flags).Invoke(null,new object[]{args[0],"starwarsbattlefront"});
        foreach (var bank in new[]{"arctic_01","walkerassault"}) {
            string dir = Path.Combine(args[1],bank);
            Directory.CreateDirectory(dir);
            string key = "animations/antanimations/levels/arctic/arctic_01/"+bank+"_win32_antstate";
            using (var src = am.GetRes(am.GetResEntry(key)))
            using (var dest = File.Create(Path.Combine(dir,"0.res"))) src.CopyTo(dest);
        }
        ExportParts(am,args[1]);
        return 0;
    }
    static void ExportParts(AssetManager am,string output) {
        const string meshName = "gameplay/vehicles/atat/at-at_mesh";
        var mesh = am.GetResAs<MeshSet>(am.GetResEntry(meshName));
        var root = am.GetEbx(am.GetEbxEntry("gameplay/vehicles/atat/at-at")).RootObject;
        var task = (Frosty.Core.Windows.FrostyTaskWindow)System.Runtime.Serialization.FormatterServices.GetUninitializedObject(typeof(Frosty.Core.Windows.FrostyTaskWindow));
        new MeshSetPlugin.FBXExporter(task).ExportFBX(root,Path.Combine(output,"at-at_mesh.fbx"),"2012","Meters",true,false,"","fbx",mesh);
    }
}
"@
$tmp = Join-Path $outputDir 'ExtractWalk.cs'
[IO.File]::WriteAllText($tmp,$source)
$compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319'
Push-Location $Frosty
try {
    & "$compiler/csc.exe" /nologo /platform:x64 /out:F030ExtractWalk.exe /r:System.Xaml.dll /r:FrostyCore.dll /r:FrostySdk.dll /r:Plugins/MeshSetPlugin.dll "/r:$compiler/WPF/WindowsBase.dll" "/r:$compiler/WPF/PresentationCore.dll" "/r:$compiler/WPF/PresentationFramework.dll" $tmp
    if ($LASTEXITCODE) { throw 'Frosty adapter compilation failed' }
    $stage = Join-Path $outputDir ([Guid]::NewGuid().ToString())
    & .\F030ExtractWalk.exe $Game $stage
    if ($LASTEXITCODE) { throw 'Game export failed' }
    foreach ($file in @("arctic_01/0.res","walkerassault/0.res","at-at_mesh.fbx")) {
        $dest = Join-Path $outputDir $file
        [IO.Directory]::CreateDirectory((Split-Path $dest)) | Out-Null
        Copy-Item -LiteralPath (Join-Path $stage $file) -Destination $dest -Force
        Remove-Item -LiteralPath (Join-Path $stage $file)
    }
    [IO.Directory]::Delete((Join-Path $stage "arctic_01"))
    [IO.Directory]::Delete((Join-Path $stage "walkerassault"))
    [IO.Directory]::Delete($stage)
} finally { Pop-Location }

