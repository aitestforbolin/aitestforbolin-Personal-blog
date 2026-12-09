# 用途：验证早报部署会请求新构建、等待对应构建完成并识别失败。
import unittest
from unittest.mock import patch
from scripts.deploy_market_briefing import deploy

class DeploymentTests(unittest.TestCase):
    def test_explicit_build_and_completion(self):
        with patch("scripts.deploy_market_briefing.api", side_effect=[
            {"url": "https://api.github.com/repos/o/r/pages/builds/42"},
            {"status": "built", "commit": "abc"}
        ]) as request:
            self.assertEqual(deploy("o/r", "token", "abc"), "abc")
            self.assertEqual(request.call_args_list[0].args[2], "POST")

    def test_does_not_accept_old_build(self):
        with patch("scripts.deploy_market_briefing.api", side_effect=[
            {}, {"status": "built", "commit": "old"}, {"status": "behind"},
            {"status": "built", "commit": "abc"}
        ]), patch("scripts.deploy_market_briefing.time.sleep") as sleep:
            self.assertEqual(deploy("o/r", "token", "abc"), "abc")
            sleep.assert_called_once()

    def test_failed_deployment_is_not_success(self):
        with patch("scripts.deploy_market_briefing.api", side_effect=[
            {}, {"status": "errored", "commit": "abc", "error": {"message": "build failed"}}
        ]):
            with self.assertRaisesRegex(RuntimeError, "build failed"):
                deploy("o/r", "token", "abc")
