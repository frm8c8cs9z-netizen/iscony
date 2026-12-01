"""テンプレートの静的ファイル参照と本番用manifestの検証。"""
import re
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import (
    ManifestStaticFilesStorage,
    staticfiles_storage,
)
from django.core.management import call_command
from django.templatetags.static import static
from django.test import SimpleTestCase, override_settings
from django.utils.functional import empty


class StaticManifestTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        pattern = re.compile(r"{%\s*static\s+(['\"])(.*?)\1\s*(?:as\s+\w+\s*)?%}")
        template_root = Path(__file__).resolve().parent / "templates"
        cls.static_paths = {
            match.group(2)
            for template in template_root.rglob("*")
            if template.is_file()
            for match in pattern.finditer(template.read_text(encoding="utf-8"))
        }

    def test_template_static_paths_exist(self):
        self.assertTrue(self.static_paths, "テンプレートのstatic参照が見つかりません")
        for path in sorted(self.static_paths):
            with self.subTest(path=path):
                self.assertIsNotNone(finders.find(path))

    def test_collectstatic_and_manifest_urls(self):
        original_storage = staticfiles_storage._wrapped
        storages = {
            **settings.STORAGES,
            "staticfiles": {
                "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage",
            },
        }
        try:
            with tempfile.TemporaryDirectory() as static_root:
                with override_settings(
                    DEBUG=False, STORAGES=storages, STATIC_ROOT=static_root,
                ):
                    staticfiles_storage._wrapped = empty
                    self.assertIsInstance(staticfiles_storage, ManifestStaticFilesStorage)
                    call_command("collectstatic", interactive=False, verbosity=0)
                    # 保存済みmanifestを新しいstorageインスタンスから読み直す。
                    staticfiles_storage._wrapped = empty
                    path = "core/js/schedule_progress_map.js"
                    url = static(path)
                    self.assertNotEqual(url, f"{settings.STATIC_URL}{path}")
                    self.assertTrue(url.endswith(".js"))
                    self.assertRegex(url, r"schedule_progress_map\.[0-9a-f]{12}\.js$")
                    self.assertTrue(self.static_paths)
                    for path in sorted(self.static_paths):
                        with self.subTest(path=path):
                            self.assertTrue(static(path))
        finally:
            staticfiles_storage._wrapped = original_storage
