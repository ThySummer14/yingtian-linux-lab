# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the two original app class trees only. No APK, deployment or signing task."""
from lab import *
from xml.etree import ElementTree as ET

SDK = TOOLS/"android"
GRADLE = TOOLS/"gradle-9.9.4/bin/gradle"
FULL_JDK = TOOLS/"jdk21"
def platform_metadata():
    # Standalone SDK .zip files do not contain sdkmanager's package.xml.
    # Keep all version fields and license references from the official Google index.
    xml=(W/"deps/android-repo.xml").read_text()
    tree=ET.fromstring(xml)
    tag=xml[xml.index("<sdk:sdk-repository"):].split(">",1)[0].replace("sdk:sdk-repository","common:repository")
    for version in ("37.0","37.2"):
        key="platforms;android-"+version
        folder=SDK/"platforms"/("android-"+version)
        meta=folder/"package.xml"
        record=tree.find(f"./remotePackage[@path='{key}']")
        assert record.findtext("type-details/api-level")==version
        props=dict(s.split("=",1) for s in (folder/"source.properties").read_text().splitlines() if "=" in s)
        assert props["AndroidVersion.ApiLevel"]==version and props["Pkg.Revision"]==record.findtext("revision/major")
        name=record.findtext("uses-license") or record.find("uses-license").attrib["ref"]
        license_tag=tree.find(f"./license[@id='{name}']")
        info=ET.Element("localPackage",{"path":key,"obsolete":"false"})
        for sub in ("type-details","revision","display-name","uses-license"):
            info.append(record.find(sub))
        contents=tag+">"+ET.tostring(license_tag,encoding="unicode")+ET.tostring(info,encoding="unicode")+"</common:repository>"
        assert ET.fromstring(contents).find('localPackage/type-details/api-level').text==version
        if not meta.exists():
            meta.write_text(contents)
        assert ET.parse(meta).find("localPackage/type-details/api-level").text==version

def gradle(n,offline=False):
    args=["sh",GRADLE,"--no-daemon","--no-configuration-cache","--max-workers=3","--console=plain",
          "-Pandroid.builder.sdkDownload=false",":app:hostClasses"]
    if offline:args.append("--offline")
    e={"GRADLE_USER_HOME":W/"cache/gradle","JAVA_HOME":FULL_JDK,
       "GRADLE_OPTS":"-Duser.home="+str(W/"home")+" -Dorg.gradle.internal.http.connectionTimeout=15000 -Dorg.gradle.internal.http.socketTimeout=50000",
       "ANDROID_HOME":SDK,"PATH":str(FULL_JDK/"bin")+":"+env()["PATH"]}
    rc,txt=run(args,W/n,extra=e,must=False,timeout=1950,log="gradle-"+n)
    print(n,rc,txt[-850:],flush=True)
    assert rc==0 and "BUILD SUCCESSFUL" in txt
    assert (W/n/"build/apk/classes/dev/idroid/panel/Gpu.class").exists()

if __name__=="__main__":
    assert __debug__
    platform_metadata()
    for n in NAMES:gradle(n,"--offline" in sys.argv)
