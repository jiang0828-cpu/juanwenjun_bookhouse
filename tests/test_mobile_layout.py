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
        desktop = HTML.split("@media (max-width: 600px)")[0]
        self.assertRegex(desktop, r"\.shelf-overview-box \{\s*display: none;")  # 分架概览全局隐藏
        for rule in (".brand-motto { display: none; }",
                     ".side-box:not(.open) #rToc { display: none; }", ".chapter-pager { position: sticky;",
                     "font-size: 16px;"):
            self.assertIn(rule, css)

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
