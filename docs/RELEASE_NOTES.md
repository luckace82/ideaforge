IdeaForge finds problems worth solving, checks whether a solution already exists and keeps your best ideas. It runs on
your computer, with no account and no server.

## New in 1.1

- Links to sources now open inside IdeaForge. You can switch back to your default browser in Settings.
- The download is larger, because it includes a browser engine.

## Install on a Mac

For Macs with Apple silicon (M1 or later). On an Intel Mac, build it with the steps in the
[README](https://github.com/luckace82/ideaforge#install-on-a-mac).

1. Download the `mac-arm64.zip` file below and open it.
2. Move **IdeaForge** to Applications and open it.
3. macOS blocks it the first time, because it isn't signed by a registered Apple developer. Open
   **System Settings > Privacy & Security** and choose **Open Anyway**.

## Install on Linux

For Ubuntu 24.04 or later on a 64-bit Intel or AMD computer. Download the `.deb` file below, then run this in the folder
it is in:

    sudo apt install ./ideaforge_*_amd64.deb

Open **IdeaForge** from your applications menu. To uninstall it, run `sudo apt remove ideaforge`. Your ideas are kept.

## Set up an AI

[Ollama](https://ollama.com) is free and private. Claude and OpenRouter also work. The
[user guide](https://github.com/luckace82/ideaforge/blob/main/docs/USER_GUIDE.md) explains each one.

## Good to know

- This is the first Mac version. It passes automated tests on a Mac, but it hasn't been used there day to day yet.
- To check your download, compare `shasum -a 256` of the file with `SHA256SUMS.txt`.
- The app includes Qt, Qt WebEngine (Chromium) and PySide6, used under the
  [LGPL and other open-source licenses](https://doc.qt.io/qtforpython-6/licenses.html). IdeaForge itself uses the MIT license.
