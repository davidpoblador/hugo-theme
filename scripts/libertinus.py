# /// script
# requires-python = ">=3.12"
# dependencies = ["fonttools", "brotli", "httpx2"]
# ///
# ABOUTME: Builds the Libertinus Serif woff2 files the blog posts use, from the official release.
# ABOUTME: Adds a Catalan locl rule that draws l·l as ŀl, so the text keeps U+00B7 and only the rendering changes.
import copy
import io
import zipfile
from pathlib import Path

import httpx2 as httpx
from fontTools import subset
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables as ot

VERSION = "7.051"
URL = f"https://github.com/alerque/libertinus/releases/download/v{VERSION}/Libertinus-{VERSION}.zip"
STYLES = {
    "Regular": "regular",
    "Italic": "italic",
    "Bold": "bold",
    "BoldItalic": "bold-italic",
}
OUT = Path(__file__).resolve().parent.parent / "static" / "s" / "fonts"
# Basic Latin, Latin-1, Latin Extended-A (every European language the sites use), punctuation, euro, trademark, minus.
UNICODES: list[int] = [
    *range(0x20, 0x7F),
    *range(0xA0, 0x180),
    *range(0x2000, 0x2070),
    0x20AC,
    0x2122,
    0x2212,
]

CATALAN_LDOT = """
languagesystem DFLT dflt;
languagesystem latn dflt;
lookup catalan_ldot {
  sub l' periodcentered' l by ldot;
  sub L' periodcentered' L by Ldot;
} catalan_ldot;
feature locl { lookup catalan_ldot; } locl;
"""


def add_catalan_ldot(font: TTFont) -> None:
    """Append the l·l rule as a locl feature of a new latn/CAT language system, keeping every existing lookup."""
    scratch = copy.deepcopy(font)
    addOpenTypeFeaturesFromString(scratch, CATALAN_LDOT, tables=["GSUB"])
    new = scratch["GSUB"].table
    gsub = font["GSUB"].table
    base: int = gsub.LookupList.LookupCount
    for lookup in new.LookupList.Lookup:
        for st in lookup.SubTable:
            for rule_set in getattr(st, "ChainSubRuleSet", None) or []:
                for rule in rule_set.ChainSubRule:
                    for rec in rule.SubstLookupRecord:
                        rec.LookupListIndex += base
            for rec in getattr(st, "SubstLookupRecord", None) or []:
                rec.LookupListIndex += base
        gsub.LookupList.Lookup.append(lookup)
    gsub.LookupList.LookupCount = len(gsub.LookupList.Lookup)

    locl = next(r for r in new.FeatureList.FeatureRecord if r.FeatureTag == "locl")
    record = ot.FeatureRecord()
    record.FeatureTag = "locl"
    record.Feature = ot.Feature()
    record.Feature.FeatureParams = None
    record.Feature.LookupListIndex = [i + base for i in locl.Feature.LookupListIndex]
    record.Feature.LookupCount = len(record.Feature.LookupListIndex)
    gsub.FeatureList.FeatureRecord.append(record)
    gsub.FeatureList.FeatureCount = len(gsub.FeatureList.FeatureRecord)

    latn = next(s for s in gsub.ScriptList.ScriptRecord if s.ScriptTag == "latn").Script
    if any(r.LangSysTag == "CAT " for r in latn.LangSysRecord):
        raise SystemExit(
            "the font already has a Catalan language system; review the rule before merging"
        )
    lang_sys = ot.LangSys()
    lang_sys.LookupOrder = None
    lang_sys.ReqFeatureIndex = 0xFFFF
    lang_sys.FeatureIndex = [
        *latn.DefaultLangSys.FeatureIndex,
        gsub.FeatureList.FeatureCount - 1,
    ]
    lang_sys.FeatureCount = len(lang_sys.FeatureIndex)
    lang_record = ot.LangSysRecord()
    lang_record.LangSysTag = "CAT "
    lang_record.LangSys = lang_sys
    latn.LangSysRecord.append(lang_record)
    latn.LangSysRecord.sort(key=lambda r: r.LangSysTag)
    latn.LangSysCount = len(latn.LangSysRecord)


def main() -> None:
    archive = zipfile.ZipFile(
        io.BytesIO(
            httpx.get(URL, follow_redirects=True, timeout=60).raise_for_status().content
        )
    )
    names: list[str] = archive.namelist()
    for style, slug in STYLES.items():
        member = next(n for n in names if n.endswith(f"/LibertinusSerif-{style}.otf"))
        font = TTFont(io.BytesIO(archive.read(member)))
        cmap = font.getBestCmap()
        assert cmap[0x140] == "ldot" and cmap[0x13F] == "Ldot", member
        add_catalan_ldot(font)
        options = subset.Options()
        options.flavor = "woff2"
        options.hinting = False
        options.desubroutinize = True
        subsetter = subset.Subsetter(options)
        subsetter.populate(unicodes=UNICODES)
        subsetter.subset(font)
        out = OUT / f"libertinus-serif-{slug}.woff2"
        font.save(out)
        print(out.name, out.stat().st_size)
    license_member = next(n for n in names if n.endswith("/OFL.txt"))
    (OUT / "libertinus-OFL.txt").write_bytes(archive.read(license_member))


if __name__ == "__main__":
    main()
