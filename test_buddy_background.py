"""Windows-only regression tests. No actual UI, clipboard or account calls."""
from unittest import TestCase, main
from unittest.mock import Mock, patch

import workbuddy_window as window
from workbuddy import Unsent


class QuietDelivery(TestCase):
    def setUp(self):
        for key in ("gui","win32api","win32clipboard","pythoncom","os","time"):
            mock=patch.object(window,key)
            setattr(self,key,mock.start())
            self.addCleanup(mock.stop)
        main_window=patch.object(window,"main_window",return_value=10)
        main_window.start()
        self.addCleanup(main_window.stop)
        self.gui.FindWindowEx.return_value=20
        self.gui.GetParent.return_value=10
        self.gui.GetClassName.return_value="Chrome_RenderWidgetHostHWND"
        self.gui.GetClientRect.return_value=(0,0,1280,1000)
        self.gui.GetForegroundWindow.return_value=30
        self.gui.IsIconic.return_value=False
        self.ui=window.Background()
        self.ui.words=Mock(return_value=[("Test",325,62)])
        self.ui.empty=Mock(return_value=((450,890),self.ui.words()))
        self.ui.send_button=Mock(return_value=(1148,968))

    def tearDown(self):
        self.gui.ShowWindow.assert_not_called()
        self.gui.SetForegroundWindow.assert_not_called()
        self.os.startfile.assert_not_called()
        self.assertFalse(self.win32clipboard.mock_calls)
        self.assertFalse(self.pythoncom.mock_calls)
        self.assertTrue(all(c[0]=="MAKELONG" for c in self.win32api.mock_calls))
        self.assertTrue(all(c.args[0]==20 for c in self.gui.PostMessage.call_args_list))

    def test_background(self):
        self.ui.send_background("问题","Test")
        self.assertEqual([c.args[1] for c in self.gui.PostMessage.call_args_list],
                         [512,513,514,258,258,256,257])

    def test_minimized(self):
        self.gui.IsIconic.return_value=True
        with self.assertRaises(Unsent):
            self.ui.send_background("问题","Test")
        self.gui.PostMessage.assert_not_called()

    def test_wrong_title(self):
        with self.assertRaises(Unsent):
            self.ui.send_background("问题","Other")
        self.gui.PostMessage.assert_not_called()

    def test_draft(self):
        self.ui.empty.return_value=None
        with self.assertRaises(Unsent):
            self.ui.send_background("问题","Test")
        self.gui.PostMessage.assert_not_called()

    def test_interrupted(self):
        self.ui.send_button.side_effect=lambda:setattr(self.gui.GetForegroundWindow,"return_value",10)
        with self.assertRaises(Unsent):
            self.ui.send_background("问题","Test")
        self.assertNotIn(256,[c.args[1] for c in self.gui.PostMessage.call_args_list])


if __name__=="__main__":
    main()
