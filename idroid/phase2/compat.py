# SPDX-License-Identifier: GPL-3.0-or-later
"""Local Pad branch candidates checked against the measured Darwin controls."""
from variants import *
import native
import vm

ORIG=W/"t15"
def vnode():
    name="tests/host/keventvnodetest.cpp"
    s=(ORIG/name).read_text()
    lines=[]
    for line in s.splitlines(True):
        lines.append(line.replace(", kChanged);",", NOTE_WRITE);") if 'check("folder:' in line else line)
        if 'check("written", (write(other' in line:
            lines.append('    ok &= check("overwritten without extending", (pwrite(other, "y", 1, 0), w.notes()), NOTE_WRITE);\n')
    txt="".join(lines)
    assert s.count(", kChanged);")-txt.count(", kChanged);")==3
    assert "overwritten without extending" in txt
    return {name:txt}

def route():
    name="kernel/bsd_net.cpp"
    s=(ORIG/name).read_text()
    def replace(old,new):
        nonlocal s
        assert s.count(old)==1,old
        s=s.replace(old,new)
    replace("enum class LocalRoute { other, loopback, unavailable };",
            "enum class LocalRoute { other, legacy_loopback, loopback, unavailable };")
    replace("  return allows_loopback ? LocalRoute::loopback : LocalRoute::unavailable;",
            """  if (!allows_loopback) return LocalRoute::unavailable;
  // Darwin 27.2 answers a legacy REMOTE_ADDRESS with lo0 and flags 0x23,
  // without the endpoint route's extra address-family flags or MTU.
  return remote.empty() ? LocalRoute::legacy_loopback : LocalRoute::loopback;""")
    replace("  } else if (route == LocalRoute::loopback) {",
            "  } else if (route == LocalRoute::loopback || route == LocalRoute::legacy_loopback) {")
    tests="tests/host/socktest.cpp"
    t=(ORIG/tests).read_text()
    old="auto path = [](int fd, const std::vector<uint8_t>& params, uint32_t* index) {"
    assert t.count(old)==1
    t=t.replace(old,"""bool has_mtu = false;
    auto path = [&](int fd, const std::vector<uint8_t>& params, uint32_t* index) {
      has_mtu = false;""")
    line="        if (gmem[2048 + at] == 5) memcpy(index, gmem + 2048 + at + 5, 4);"
    assert t.count(line)==1
    t=t.replace(line,line+"\n        if (gmem[2048 + at] == 10) has_mtu = true;")
    check="path(second, address(13, ip), &index) == 0x23 && index == 1"
    assert t.count(check)==1
    t=t.replace(check,check+" && !has_mtu")
    return {name:s,tests:t}

def build():
    m=json.loads((REPORTS/"reference.json").read_text())
    assert all(r==dict(create=2,rename=2,remove=2,extend=6,overwrite=2) for r in m["vnode"])
    assert all(r["loopback"] and r["flags"]==35 and not r["mtu"] for a in m["route"] for r in a if r["tag"]==13)
    v=Path(tempfile.mkdtemp(prefix="compat-",dir=W))
    for name,sha in table("t15").items():
        src=ORIG/name
        if src.is_file():
            assert blob_id(src.read_bytes())==sha,name
            (v/name).parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(src,v/name)
    patches={key:change(v,ORIG,fn(),key) for key,fn in [
            ("t15-vnode-test",vnode),("t15-legacy-loopback",route)]}
    print("patched",patches,flush=True)
    b=dict(kernel=native.kernel(v.name))
    b.update(native.host(v.name))
    assert set(b["tests"])==set(json.loads((REPORTS/"native.json").read_text())["builds"]["t15"]["tests"])
    save(W/"out/candidate-location.json",{"dir":v.name})
    save(REPORTS/"candidate-build.json",dict(build=b,patches=patches))
    print("built",len(b["tests"]),flush=True)

def candidate_source():
    f=json.loads((W/"out/candidate-location.json").read_text())["dir"]
    assert re.fullmatch(r"compat-[A-Za-z0-9_-]+",f)
    b=json.loads((REPORTS/"candidate-build.json").read_text())["build"]
    return W/f/"build",b

def test():
    r=vm.test("t15",candidate=candidate_source())
    save(REPORTS/"candidate-vm.json",r)
if __name__=="__main__":
    assert __debug__
    if "--test" not in sys.argv:build()
    if "--build" not in sys.argv:test()
