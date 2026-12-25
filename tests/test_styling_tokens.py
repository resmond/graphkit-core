"""Design's radius, border and signal-colour tokens (D69, 2026-12-20) and the hard-coded styling
count behind qt-graphkit's ratchet."""

from pathlib import Path

from graphkit_core.mwidget import design as D
from graphkit_core.mwidget import hard_coded as H


def test_radii_scale_with_zoom_and_a_pill_stays_a_pill():
    assert D.RADIUS == D.radius("medium") and D.RADIUS_SMALL == D.radius("small")
    sizes = [D.radius(k) for k in ("tiny", "small", "medium", "large", "xlarge", "pill")]
    assert sizes == sorted(sizes)
    assert D.radius("small", 2.0) == 2 * D.radius("small") and D.radius("tiny", 0.01) == 1
    assert D.radius("pill", 0.5) == D.radius("pill")
    assert D.BORDER["thin"] < D.BORDER["thick"]


def test_every_scheme_has_the_signal_roles_and_alpha_colours_read_back():
    for s in D.SCHEMES:
        for role in ("mark", "on-mark", "info", "ok", "error", "warn", "danger"):
            assert D.colour(s, role).startswith("#") and len(D.colour(s, role)) == 7
    assert D.rgba_of("#e0a43a", 40) == (224, 164, 58, 40)
    assert D.rgba("#e0a43a", 40) == "rgba(224, 164, 58, 40)"


def test_the_hook_method_follows_the_night_hook_line_by_line():
    text = "\n".join(
        [
            'a = "#e0a43a"; b = "#fff"',  # colour (one line, two hits)
            "QColor(240, 176, 64)",  # colour
            "QColor(*rgba_of(x, 3))",  # a token: not counted
            "QLabel { border: 1px solid; border-radius: 4px; padding: 2px; }",  # px radius margins
            "padding: {s0}px",  # margins (any padding line), not px (no digit)
            "lay.setContentsMargins(0, 0, 0, 0)",  # margins
            "lay.setContentsMargins(s, s, s, s)",  # a token
            "p.drawRoundedRect(r, 7, 7)",  # radius
        ]
    )
    assert H.count_text(text, "hook") == {"colour": 2, "px": 1, "margins": 3, "radius": 2}
    # by value: the token padding and the all-zero margins are not hard-coded
    assert H.count_text(text) == {"colour": 2, "px": 1, "margins": 1, "radius": 2}


def test_values_count_only_real_values():
    yes = [
        'a = "#e0a43a"',
        'b = "#fff"',
        'c = "#11223344"',
        "color: #abc;",
        "QColor(240, 176, 64)",
        "lay.setContentsMargins(8, 0, 0, 0)",
        "lay.setContentsMargins(round(12 * z), 0, 0, 0)",
        "lay.setSpacing(6)",
        '"QLabel { padding: 0 10px; }"',
        '"QLabel { margin: 2px; }"',
        '"QLabel { border-radius: 6px; }"',
        'f"QLabel {{ border-top-left-radius: 4px; }}"',
        "p.drawRoundedRect(r, 7, 7)",
        "p.drawRoundedRect(R(0, 0, w, h), 4, 4)",
        "path.addRoundedRect(0, 0, w, h, 2.5, 2.5)",
    ]
    no = [
        '"QFrame#mpanel { color: red; }"',  # a selector after a name
        '"#add { color: red; }"',  # a bare id selector
        '"#add-channel"',  # an id with a hyphen
        '"#12345"',  # five digits is no colour
        "QColor(*rgba_of(x, 3))",
        "lay.setContentsMargins(0, 0, 0, 0)",
        "lay.setContentsMargins(D.space(1), D.space(0, d), s, s)",
        "lay.setSpacing(0)",
        "lay.setSpacing(self.GAP)",
        'f"QLabel {{ padding: {s0}px {2 * pad}px; margin: 0; }}"',
        "f\"QLabel {{ border-radius: {D.radius('large')}px; }}\"",
        "p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), glow, glow)",
        "p.drawRoundedRect(r, D.RADIUS, D.RADIUS)",
        'p.drawRoundedRect(r, D.radius("small", z), D.radius("small", z))',
        "x = radius(kind) + BORDER['thin']",
    ]
    for line in yes:
        assert sum(H.count_text(line).values()) - H.count_text(line)["px"] == 1, line
    for line in no:
        assert sum(H.count_text(line).values()) - H.count_text(line)["px"] == 0, line


def test_the_ratchet_holds_on_falls_and_names_each_rise(tmp_path: Path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text('C = "#123456"\nM = "margin: 2px"\n')
    (tmp_path / "pkg" / "plain.py").write_text("x = 1\n")
    counts = H.count_tree(tmp_path)
    assert counts == {"pkg/a.py": {"colour": 1, "px": 1, "margins": 1, "radius": 0}}
    baseline = tmp_path / "baseline.json"
    assert H.main([str(tmp_path), "--baseline", str(baseline), "--write"]) == 0
    assert H.load(baseline) == counts and H.main([str(tmp_path), "--baseline", str(baseline)]) == 0
    (tmp_path / "pkg" / "a.py").write_text('C = "#123456"\n')  # fell: still held
    r = H.compare(H.load(baseline), H.count_tree(tmp_path))
    assert r.held and ("pkg/a.py", "px", 1, 0) in r.falls
    (tmp_path / "pkg" / "new.py").write_text('X = "#abcdef"\n')  # a new file counts from 0
    r = H.compare(H.load(baseline), H.count_tree(tmp_path))
    assert not r.held and r.rises == [("pkg/new.py", "colour", 0, 1)]
    assert "pkg/new.py: colour rose 0 -> 1" in H.report(r)
    assert H.main([str(tmp_path), "--baseline", str(baseline)]) == 1


def test_the_agents_roles_in_every_scheme():
    for s in D.SCHEMES:
        for role in ("agent", "hearing", "working", "selected"):
            assert D.colour(s, role).startswith("#") and len(D.colour(s, role)) == 7
    assert (D.colour("dark", "agent"), D.colour("dark", "working")) == ("#ff9f1c", "#4c9be8")


def test_the_authoring_cards_looks_are_one_table_per_contrast():
    from graphkit_core.mwidget.card_looks import CARD_LOOKS, PARTS

    assert set(CARD_LOOKS) == {"strong", "soft"}
    for table in CARD_LOOKS.values():
        assert tuple(table) == PARTS
        for look in table.values():
            assert all(c.startswith("#") for c in (look.fill, look.border, look.text))
            assert 0 < look.rest <= 1
    assert CARD_LOOKS["strong"]["chosen"].border == D.colour("dark", "accent-text")


def _contrast(a: str, b: str) -> float:
    def light(hexa: str) -> float:
        parts = [v / 255 for v in D.rgba_of(hexa, 0)[:3]]
        parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    one, other = sorted((light(a), light(b)), reverse=True)
    return (one + 0.05) / (other + 0.05)


def test_every_text_can_be_read_and_the_edge_of_a_control_is_seen():
    """The style guide's figures: text 4.5 to 1 on every ground, a control's edge 3 to 1."""
    grounds = ("window", "surface", "surface-raised", "input")
    low = []
    for s in ("dark", "light"):
        c = D.COLOURS[s]
        pairs = [(r, g) for r in ("text", "text-dim", "title", "accent-text") for g in grounds]
        pairs += [(r, "surface") for r in ("mark", "warn", "error", "ok", "info", "agent")]
        pairs += [("accent-text", "accent-soft"), ("text", "hover"), ("on-mark", "mark")]
        low += [(s, *p) for p in pairs if _contrast(c[p[0]], c[p[1]]) < 4.5]
        for fill in (*D.BUTTON[s]["rest"][1:], *D.BUTTON[s]["hover"][1:]):
            low += [(s, "text", fill)] if _contrast(c["text"], fill) < 4.5 else []
        low += [(s, "control-edge")] if _contrast(c["control-edge"], c["input"]) < 3 else []
        low += [(s, "accent edge")] if _contrast(c["accent"], c["surface"]) < 3 else []
    assert not low


def test_a_control_has_all_its_states_and_its_pictures_are_there():
    for s in D.SCHEMES:
        text = D.controls_qss(s, "QFrame#card", 1.4)
        for state in ("", ":hover", ":focus", ":pressed", ":checked", ":disabled"):
            assert f"QFrame#card QPushButton{state}" in text
        assert D.raised(s) != D.raised(s, "hover") != D.raised(s, "sunk")
        for name in ("down", "tick", "dot"):
            assert Path(D.sign(name, s)).is_file() and D.sign(name, s) in text


def test_a_label_is_strong_and_its_fact_soft():
    said = D.label_html("Files <3", "4 nodes")
    assert "&lt;3" in said and said.index("700") < said.index("400") < said.index("4 nodes")
    assert "400" not in D.label_html("Files")


def test_a_popup_from_a_panel_has_a_ground_and_a_text_of_its_own():
    for s in D.SCHEMES:
        for density in D.DENSITY:
            text = D.chrome_qss(s, density)  # in every panel's sheet, a plain one's too
            for part in ("QMenu", "QMenu::item:selected", "QDialog", "QMessageBox"):
                assert f"QFrame#mpanel {part}" in text
            assert text.index("QFrame#mpanel {") < text.index("QFrame#mpanel QMenu {")
