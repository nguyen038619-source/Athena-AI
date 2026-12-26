"""Create a private local VSIX from the offline Node build; never publish it."""
from pathlib import Path
import json
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EDITOR = ROOT / "editors/vscode"
subprocess.run(["node", str(EDITOR / "scripts/build.cjs")], check=True)
metadata = json.loads((EDITOR / "package.json").read_text())
target = ROOT / "dist" / (metadata["name"] + "-" + metadata["version"] + ".vsix")
target.parent.mkdir(exist_ok=True)
manifest = '''<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
 <Metadata><Identity Language="en-US" Id="athena-codejudge-local" Version="0.1.0" Publisher="athena-local"/>
 <DisplayName>ATHENA CodeJudge (Local)</DisplayName><Description xml:space="preserve">Local standalone CodeJudge adapter</Description><Tags>codejudge</Tags>
 <Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="^1.90.0"/><Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="workspace"/><Property Id="Microsoft.VisualStudio.Code.ExecutesCode" Value="true"/></Properties></Metadata>
 <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
 <Dependencies/><Prerequisites/>
 <Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets>
</PackageManifest>'''
content_types = '''<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="json" ContentType="application/json"/>
 <Default Extension="js" ContentType="application/javascript"/>
 <Default Extension="md" ContentType="text/markdown"/>
 <Default Extension="vsixmanifest" ContentType="text/xml"/>
</Types>'''
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.writestr("extension.vsixmanifest", manifest)
    archive.writestr("[Content_Types].xml", content_types)
    for file in [EDITOR / "package.json", *(EDITOR / "dist").glob("*.js")]:
        archive.write(file, "extension/" + str(file.relative_to(EDITOR)))
    archive.write(ROOT / "LICENSE-PROPOSAL.md", "extension/LICENSE-PROPOSAL.md")
print("Created local VSIX: " + str(target.relative_to(ROOT)))
