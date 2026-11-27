#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit & integration tests for BNI Gingui weekly updater and verification gate."""

from __future__ import annotations

import datetime
import json
import pathlib
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest import mock
import argparse

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

import gingui_weekly_updater as updater  # noqa: E402


class GinguiWeeklyUpdaterTests(unittest.TestCase):
    def test_1120_caption_parses_only_its_own_post(self) -> None:
        reel = "https://www.facebook.com/reel/998310132595935/"
        text = (
            "BNI 台南市區-金貴鈦金分會和蘇俊丞\n2026年11月1日\n"
            "骨頭常常卡卡、關節不順⁉️\n"
            "🎤 主講人｜俊丞\n🧘🏻‍♀️ 專業｜調理保健\n💼 公司｜CTLS體研社\n"
            "俊丞將分享身體與關節的活動能力。\n"
            "🔸 關注自身健康的朋友（To C）\n"
            "🔥 從個人健康到企業健康，讓專業成為合作的起點！\n"
            "📅 11/20 歡迎一起來交流！\n"
            "BNI 台南市區-金貴鈦金分會──和其他人\n2026年10月26日\n"
            "👔【從一套訂製西裝，看懂紳士品味】\n"
            "🎤 主講人｜施雨彤\n專業領域｜西裝訂製業\n公司｜西裝工廠\n"
            "合作夥伴招募\n🔹 服裝設計師\n理想引薦對象\n🔹 新郎\n"
        )
        info = {"body_excerpt": text, "main_page": {"links": [
            {"href": reel, "text": "BNI 台南市區-金貴鈦金分會和蘇俊丞 骨頭常常卡卡"},
            {"href": "https://www.facebook.com/reel/1316954077140419/", "text": "施雨彤 西裝"},
        ]}}
        parsed = updater.parse_speaker_from_chrome_info(
            info, datetime.date(2026, 11, 20),
            datetime.datetime.fromisoformat("2026-11-13T12:30:00+08:00"),
        )
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["speaker_name"], "俊丞")
        self.assertEqual(parsed["profession"], "調理保健")
        self.assertEqual(parsed["company"], "CTLS體研社")
        self.assertEqual(parsed["topic_headline"], "從個人健康到企業健康")
        self.assertFalse(parsed["headline_is_official_title"])
        self.assertEqual(parsed["reel_url"], reel)
        self.assertEqual(parsed["partners"], "")
        self.assertEqual(parsed["ideal_referral"], "")
        self.assertEqual(updater.validate_source_payload(parsed), [])
        self.assertIsNone(updater.parse_speaker_from_chrome_info(
            {**info, "body_excerpt": text.replace("📅 11/20", "📅 11/2")},
            datetime.date(2026, 11, 20),
            datetime.datetime.fromisoformat("2026-11-13T12:30:00+08:00"),
        ))
        self.assertIsNone(updater.parse_speaker_from_chrome_info(
            {**info, "body_excerpt": text.replace("BNI 台南市區-金貴鈦金分會和蘇俊丞", "未知版型")},
            datetime.date(2026, 11, 20),
            datetime.datetime.fromisoformat("2026-11-13T12:30:00+08:00"),
        ))

    def test_readable_chrome_with_unknown_format_is_not_login_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            chrome = {"checked": True, "found_tab": True, "body_excerpt": "金貴粉專可讀，但沒有 11/20 公告"}
            http = {"ok": False, "login_wall_detected": True, "error_type": "http_error"}
            with mock.patch.object(updater, "CONTENT_DIR", pathlib.Path(tmp)), \
                 mock.patch.object(updater, "inspect_open_chrome_fanpage", return_value=chrome), \
                 mock.patch.object(updater, "fetch_http_url", return_value=http):
                rc = updater.cmd_fetch_source(argparse.Namespace(
                    now="2026-11-13T12:00:00+08:00", target_friday="2026-11-20", check_open_chrome=True,
                ))
                result = json.loads((pathlib.Path(tmp) / "latest-source-check.json").read_text())
        self.assertNotEqual(rc, 0)
        self.assertEqual(result["status"], "caption_incomplete_video_unchecked")

    def test_compute_target_friday(self) -> None:
        # Friday 06:00 (before meeting start) -> same day Friday
        dt_before = datetime.datetime.fromisoformat("2026-11-06T06:00:00+08:00")
        self.assertEqual(updater.compute_target_friday(dt_before).isoformat(), "2026-11-06")

        # Friday 12:00 (weekly schedule slot after morning meeting) -> next Friday (+7 days)
        dt_noon = datetime.datetime.fromisoformat("2026-11-06T12:00:00+08:00")
        self.assertEqual(updater.compute_target_friday(dt_noon).isoformat(), "2026-11-13")

        # Monday -> coming Friday
        dt_mon = datetime.datetime.fromisoformat("2026-11-09T09:30:00+08:00")
        self.assertEqual(updater.compute_target_friday(dt_mon).isoformat(), "2026-11-13")

    def test_validate_source_payload_rejects_invalid_and_accepts_valid(self) -> None:
        bad = {"meeting_date": "2026-11-09", "speaker_name": "測試"}  # Monday, missing fields
        errs = updater.validate_source_payload(bad)
        self.assertTrue(any("不是星期五" in e for e in errs))
        self.assertTrue(any("缺少必要欄位" in e for e in errs))

        good = {
            "meeting_date": "2026-11-13",
            "speaker_name": "測試講者",
            "profession": "專業顧問業代表",
            "company": "測試股份有限公司",
            "topic_headline": "把流程做對，讓每一次引薦都算數",
            "topic_svg_line1": "把流程做對",
            "topic_svg_line2": "讓每一次引薦都算數",
            "topic_paragraphs": ["從真實合作案例出發，拆解跨產業協作三個關鍵節點。"],
            "partners": "會計師、律師、品牌設計",
            "ideal_referral": "準備擴編團隊的中小企業主",
            "dream_referral": "連鎖體系總部決策者",
            "reel_url": "https://www.facebook.com/reel/123456789012345/",
            "source_post_url": "https://www.facebook.com/reel/123456789012345/",
            "fetched_at": "2026-11-09T10:00:00+08:00",
        }
        self.assertEqual(updater.validate_source_payload(good), [])

    def test_close_expired_blocks_false_success_and_speaker_update_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            docs_copy = tmp_path / "docs"
            content_copy = tmp_path / "content"
            shutil.copytree(REPO_ROOT / "docs", docs_copy)
            content_copy.mkdir(parents=True, exist_ok=True)

            # Pick a Friday after every copied archive; a fixed date eventually
            # collides with a real card and tests the wrong source/meeting.
            archive_dates = [datetime.datetime.strptime(value, "%Y%m%d").date()
                             for value in re.findall(r'id="archive-reel-(\d{8})"',
                                                     (docs_copy / "videos.html").read_text())]
            self.assertTrue(archive_dates)
            target_friday = max(archive_dates) + datetime.timedelta(days=7)
            target_compact = target_friday.strftime("%Y%m%d")
            ref_dt = datetime.datetime.combine(target_friday - datetime.timedelta(days=7),
                                               datetime.time(12), tzinfo=updater.TPE)

            # 1. Verify close_expired state passes local hygiene but DOES NOT pass upcoming_speaker_updated
            updater.apply_close_expired(docs_copy, ref_dt.date().isoformat())
            status_closed = updater.verify_site_status(
                docs_dir=docs_copy,
                content_dir=content_copy,
                ref_dt=ref_dt,
                target_friday=target_friday,
                run_node_test=False,
            )
            self.assertTrue(status_closed["local_hygiene_ok"], status_closed["hygiene_errors"])
            self.assertFalse(status_closed["upcoming_speaker_updated"])
            self.assertEqual(status_closed["verdict"], "blocked_upcoming_speaker_not_updated")

            # 2. Apply verified next-week speaker update in isolated temp docs_copy
            sample_source = {
                "meeting_date": target_friday.isoformat(),
                "speaker_name": "範例講者",
                "profession": "企業管理顧問業代表",
                "company": "金貴範例顧問有限公司",
                "topic_headline": "跨產業商務引薦的實戰方法",
                "topic_svg_line1": "跨產業商務引薦",
                "topic_svg_line2": "從信任到成交的實戰方法",
                "topic_paragraphs": [f"這支影片為 {target_friday.month}/{target_friday.day} 主講的演講前預告，分享跨業合作標準流程。"],
                "partners": "會計師、法律顧問、空間設計",
                "ideal_referral": "台南在地企業負責人",
                "dream_referral": "跨區連鎖品牌創辦人",
                "reel_url": "https://www.facebook.com/reel/999888777666555/",
                "source_post_url": "https://www.facebook.com/reel/999888777666555/",
                "fetched_at": ref_dt.isoformat(),
            }
            (content_copy / f"speaker-source-{target_compact}.json").write_text(
                json.dumps(sample_source, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            updater.apply_speaker_update(docs_copy, sample_source, ref_dt.date().isoformat())

            # Verify SVG, index.html, videos.html, join.html, and sitemap.xml
            self.assertTrue((docs_copy / f"assets/photos/focus-{target_compact}.svg").exists())
            status_updated = updater.verify_site_status(
                docs_dir=docs_copy,
                content_dir=content_copy,
                ref_dt=ref_dt,
                target_friday=target_friday,
                run_node_test=False,
            )
            self.assertTrue(status_updated["local_hygiene_ok"], status_updated["hygiene_errors"])
            self.assertTrue(status_updated["upcoming_speaker_updated"], status_updated["upcoming_missing_reasons"])
            self.assertEqual(status_updated["verdict"], "verified_ok")

            # A valid-shaped receipt for another speaker must not turn a stale site green.
            sample_source["speaker_name"] = "另一位講者"
            (content_copy / f"speaker-source-{target_compact}.json").write_text(
                json.dumps(sample_source, ensure_ascii=False), encoding="utf-8",
            )
            mismatch = updater.verify_site_status(
                docs_dir=docs_copy, content_dir=content_copy, ref_dt=ref_dt,
                target_friday=target_friday, run_node_test=False,
            )
            self.assertFalse(mismatch["upcoming_speaker_updated"])
            self.assertTrue(any("講者與來源回執不符" in reason for reason in mismatch["upcoming_missing_reasons"]))

    def theme_source(self):
        return json.loads((REPO_ROOT / "content/speaker-source-20261127.json").read_text())

    def test_theme_svg_keeps_play_button_band_clear(self):
        for count in (1, 2, 3, 6):
            with self.subTest(members=count):
                source = self.theme_source()
                source["featured_members"] = [
                    {**source["featured_members"][i % 2], "name": f"成員{i + 1}"}
                    for i in range(count)
                ]
                root = ET.fromstring(updater.render_focus_svg(source))
                texts = root.findall(".//{http://www.w3.org/2000/svg}text")
                self.assertEqual(len(texts), 9 + 2 * count)
                for text in texts:
                    y = float(text.attrib["y"])
                    size = float(text.attrib["font-size"])
                    self.assertFalse(640 <= y <= 880, text.text)
                    # Conservative glyph bounds: full em ascent, 0.2 em descent.
                    self.assertTrue(y + 0.2 * size < 640 or y - size > 880, text.text)
                members = texts[4:-5]
                self.assertTrue(all(float(t.attrib["y"]) < 640 for t in members[:2]))
                self.assertTrue(all(float(t.attrib["y"]) > 880 for t in members[2:]))
                # Each member line stays separate and above the meeting footer.
                for current, following in zip(members, members[1:] + texts[-5:-4]):
                    bottom = float(current.attrib["y"]) + 0.2 * float(current.attrib["font-size"])
                    top = float(following.attrib["y"]) - float(following.attrib["font-size"])
                    self.assertLess(bottom, top)

    def test_single_speaker_svg_matches_pre_fix_golden(self):
        for date in ("20261106", "20261113", "20261120"):
            with self.subTest(date=date):
                source = json.loads((REPO_ROOT / f"content/speaker-source-{date}.json").read_text())
                golden = (REPO_ROOT / f"tests/fixtures/focus-single-{date}.svg").read_text()
                self.assertEqual(updater.render_focus_svg(source), golden)
                source["format"] = "single_speaker"
                self.assertEqual(updater.render_focus_svg(source), golden)

    def test_theme_caption_and_frame_receipts_validate(self):
        source = self.theme_source()
        made = updater.build_theme_day_source(source["source_excerpt"], source["featured_members"],
            datetime.date(2026, 11, 27), source["reel_url"], source["fetched_at"], source["topic_paragraphs"])
        self.assertEqual(updater.validate_source_payload(made), [])
        self.assertEqual([m["name"] for m in made["featured_members"]], ["陳令緯", "黃筱涵"])

    def test_theme_cannot_borrow_adjacent_december_4_post(self):
        source = self.theme_source()
        with self.assertRaises(ValueError):
            updater.build_theme_day_source(source["source_excerpt"] + "\n12/4 主講人｜陳宏億 公司｜別家公司",
                source["featured_members"], datetime.date(2026, 11, 27), source["reel_url"], source["fetched_at"], source["topic_paragraphs"])
        source["featured_members"][1]["evidence"]["reel_url"] = "https://www.facebook.com/reel/2056461168385443/"
        self.assertTrue(updater.validate_source_payload(source))

    def test_theme_missing_or_invalid_evidence_blocks_update(self):
        for evidence in (None, {}, {"type":"video_frame", "seconds":4.5, "sha256":"bad", "reel_url":"https://www.facebook.com/reel/1065215876573624/"}):
            source = self.theme_source()
            source["featured_members"][0]["evidence"] = evidence
            self.assertTrue(updater.validate_source_payload(source))
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(ValueError):
                    updater.apply_speaker_update(pathlib.Path(tmp), source, "2026-11-20")

    def test_caption_evidence_must_contain_member_fields(self):
        source = self.theme_source()
        member = source["featured_members"][0]
        member["evidence"] = {"type":"caption", "reel_url":source["reel_url"], "excerpt":"今天分享的這兩位老闆"}
        self.assertTrue(updater.validate_source_payload(source))
        excerpt = member["name"] + member["company"] + member["role"]
        source["source_excerpt"] += "\n" + excerpt
        member["evidence"]["excerpt"] = excerpt
        self.assertEqual(updater.validate_source_payload(source), [])

    def test_source_status_classification(self):
        target = datetime.date(2026, 11, 27)
        base = {"checked":True, "found_tab":True}
        cases = [({}, "not_checked_http_only"),
            ({"checked":False, "error":"timeout"}, "browser_unreadable"),
            ({**base, "js_error":"disabled"}, "browser_unreadable"),
            ({**base, "body_excerpt":"登入以繼續", "url":"https://www.facebook.com/login/"}, "login_required"),
            ({**base, "body_excerpt":"金貴最新公告 12/4"}, "source_not_announced"),
            ({**base, "body_excerpt":"11／27 居家主題日"}, "caption_incomplete_video_unchecked"),
            ({**base, "body_excerpt":"11／27 居家主題日", "video_checked":True}, "parser_unsupported_format")]
        for info, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(updater.classify_source_status(info, target), expected)

    def test_http_only_is_never_login_required(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(updater, "CONTENT_DIR", pathlib.Path(tmp)), mock.patch.object(updater, "fetch_http_url", return_value={"ok":False, "login_wall_detected":True}):
            self.assertEqual(updater.cmd_fetch_source(argparse.Namespace(now="2026-11-20T19:00:00+08:00", target_friday="2026-11-27", check_open_chrome=False)), 2)
            self.assertEqual(json.loads((pathlib.Path(tmp)/"latest-source-check.json").read_text())["status"], "not_checked_http_only")

    def test_theme_update_preserves_archive_and_is_idempotent(self):
        import re
        with tempfile.TemporaryDirectory() as tmp:
            docs = pathlib.Path(tmp)/"docs"
            shutil.copytree(REPO_ROOT/"docs", docs)
            source = self.theme_source()
            reels_before = set(re.findall(r"facebook.com/reel/([0-9]+)", (docs/"videos.html").read_text()))
            updater.apply_speaker_update(docs, source, "2026-11-20")
            first = {name:(docs/name).read_bytes() for name in ("index.html","join.html","videos.html","assets/photos/focus-20261127.svg")}
            updater.apply_speaker_update(docs, source, "2026-11-20")
            self.assertEqual(first, {name:(docs/name).read_bytes() for name in first})
            self.assertTrue(reels_before.issubset(set(re.findall(r"facebook.com/reel/([0-9]+)", (docs/"videos.html").read_text()))))
            content = docs/"../content"; content.mkdir()
            (content/"speaker-source-20261127.json").write_text(json.dumps(source))
            verified = updater.verify_site_status(docs, content, updater.now_tpe(), datetime.date(2026,11,27), False)
            self.assertTrue(verified["upcoming_speaker_updated"], verified)
            for name in ("index.html", "videos.html"):
                text = (docs/name).read_text()
                section = text.split('2026-11-27（五）06:30')[1].split('</article>')[0] if name=="videos.html" else text.split('<section class="focus-strip">')[1].split('</section>')[0]
                self.assertIn("陳令緯", section)
                self.assertIn("黃筱涵", section)
                self.assertNotIn("主講者", section)
                self.assertNotIn("陳宏億", section)


if __name__ == "__main__":
    unittest.main()
