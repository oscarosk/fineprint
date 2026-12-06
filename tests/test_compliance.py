from fineprint.compliance import check_compliance


def _w(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


SPEC = """Section 26 13 00 Switchgear
- Switchgear shall be listed to UL 1558.
- Main bus rated 3000 A minimum, copper bus.
- Short-circuit rating at least 65 kA.
- Three phase, 4 wire, 60 Hz, 480 V.
- Enclosure: NEMA 3R.
- Must Use SMU-20 Style Fuses
- The vendor shall provide training for the owner's staff.
"""


def test_deviations_compliance_and_silence(tmp_path):
    spec = _w(tmp_path, "spec.md", SPEC)
    a = _w(tmp_path, "a.md", "Switchboard listed to UL 891. Main bus 3000 A, aluminum bus. Rated 50 kA. NEMA 3R. 3 phase 60 Hz.")
    b = _w(tmp_path, "b.md", "Switchgear per UL 1558, 3200 A copper bus, 65 kA short circuit rating, NEMA 3R, three phase, 60 Hz. SMU-20 style fuses.")
    c = _w(tmp_path, "c.md", "Model PSE-6-43212. See BOM attached.")
    env = check_compliance(spec, [a, b, c], vendors=["A", "B", "C"])
    m, reqs = env.result["matrix"], {r["says"]: r["id"] for r in env.result["requirements"]}
    assert m["A"][reqs["meets UL 1558"]]["status"] == "deviates"  # UL 891 switchboard offered for UL 1558 switchgear
    assert m["A"][reqs["copper bus"]]["status"] == "deviates"
    assert m["A"][reqs["interrupting rating at least 65 kA"]]["status"] == "deviates"
    assert m["B"][reqs["bus rating at least 3000 A"]]["status"] == "complies"  # 3200 A meets 3000 A minimum
    assert all(v["status"] == "complies" for v in m["B"].values())
    assert all(v["status"] == "not stated" for v in m["C"].values())  # a model number is not a rating
    assert any("training" in x for x in env.result["checked_by_person"])
    assert env.needs_human and any(f.code == "spec_deviation" and f.sources for f in env.findings)


def test_two_values_one_requirement_is_unclear(tmp_path):
    spec = _w(tmp_path, "spec.md", "Bus rated at least 1200 A.")
    a = _w(tmp_path, "a.md", "Option 1: bus 800 A.\nOption 2: bus 1200 A.")
    env = check_compliance(spec, [a], vendors=["A"])
    assert list(env.result["matrix"]["A"].values())[0]["status"] == "unclear"
