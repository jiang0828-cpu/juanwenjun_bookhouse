"""手机版布局：只在窄屏生效的样式与阅读页交互都在模板里。"""
import re
import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "public" / "index.html").read_text(encoding="utf-8")


class MobileLayoutTest(unittest.TestCase):
    def mobile_css(self) -> str:
        m = re.search(r"@media \(max-width: 600px\) \{([\s\S]*?)\n    \}\n", HTML)
        self.assertIsNotNone(m, "缺少手机版样式块")
        return m.group(1)

    def test_mobile_rules_present(self):
        css = self.mobile_css()
        for rule in (".brand-motto { display: none; }", ".shelf-overview-box { display: none; }",
                     ".side-box:not(.open) #rToc { display: none; }", ".chapter-pager { position: sticky;",
                     "font-size: 16px;"):
            self.assertIn(rule, css)

    def test_shelf_bar_does_not_widen_page(self):
        # 纵向 flex 一旦 wrap，整行按内容撑宽，会把手机页面横向撑破（微信里右侧留白）
        css = self.mobile_css()
        self.assertIn(".shelf-header { padding: 12px; min-width: 0; flex-wrap: nowrap; }", css)
        self.assertIn("flex-direction: column; flex-wrap: nowrap !important;", css)

    def test_toc_collapses_only_on_mobile(self):
        # 桌面默认样式不隐藏卷目，箭头只在手机显示
        desktop = HTML.split("@media (max-width: 600px)")[0]
        self.assertIn(".toc-toggle .toc-arrow { display: none; }", desktop)
        self.assertNotIn("#rToc { display: none", desktop)

    def test_reader_hooks_exist(self):
        for hook in ('id="readerToolbar"', 'id="tocBox"', 'id="tocToggle"', "lastReaderWorkId",
                     'matchMedia("(max-width: 600px)")'):
            self.assertIn(hook, HTML)


if __name__ == "__main__":
    unittest.main()
