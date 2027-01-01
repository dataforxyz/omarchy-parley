# Settings, keys and audio tests

Click the gear, press **Ctrl+,** in Parley or middle-click the bar icon. Settings lets you change the text size and pane layout. **Setup** opens the engine, language and recording choices.

## Interface language

To change the menus and help, use **Setup → Region → Language** in Omarchy. Parley follows the desktop language immediately and leaves the spoken and translation languages alone. The interface supports Arabic, English, French, German, Hindi, Italian, Japanese, Korean, Portuguese (Brazil and Portugal), Simplified Chinese and Spanish. Other languages fall back to English.

## Check your API key

In **Setup**, choose **Check key** beside your saved API key. For a new key, paste it and choose **Save key** or press **Enter** first. Saving a key never contacts the provider. Neither step starts listening.

- **OpenAI Live** and **Google Live** ask the provider to accept the selected mode and languages, then disconnect before sending audio.
- **OpenAI Phrases** checks whether the key can read the required model details. To verify text translation, select **Translate** and choose **Test translation**. This separate button sends “Hola, buenas tardes.” to OpenAI for translation into your selected language. A small charge may apply.

**Phrases** is the engine name in Parley. For a restricted key, look under [OpenAI key permissions](https://platform.openai.com/api-keys). Phrases needs **Audio → Request** for transcription and **Chat completions → Request** for translation. Save your changes and retry. If access is still denied, ask the project owner about `gpt-6-luna`. **OpenAI Live** uses **Realtime**. Choose **Transcribe** if you only need the original words.

Neither test sends audio or call transcripts. They cannot confirm your remaining credit or guarantee a future call will work. Changing the engine, mode or languages clears the result.

## Bar icon

Turn on **Show bar icon** to keep Parley on the bar. Under it, enable **Only while active** to show the icon during caption sessions and audio tests. It stays visible through silence and reconnects so you can still right-click to stop. Turning off **Show bar icon** hides it completely and remembers both options underneath.

With the icon hidden, run `omarchy-shell shell summon dataforxyz.parley '{}'` to open Parley without starting a call. Press **Ctrl+,** to change the icon settings.

The bar shows headphones while Parley listens and a dot while it saves audio. Pause and connection warnings appear beside the dot. Turn off **Use status colors** to match the other bar icons.

## Test your audio

Choose **Test audio** before a call, even without an API key or a model. The tests use the default sound devices. Nothing is uploaded or saved.

- **Test playback** checks for computer audio for four seconds. Play a video while the meter is visible.
- **Test mic** listens for three seconds. If the input captures computer audio, choose a microphone in Sound settings. Check **Play my voice back once** to hear the sample after capture stops. Your mic preference for calls stays the same.
- **Play tone** sends a short, quiet beep to your speakers or headphones. If you hear nothing, check the output and volume in Sound settings.

To stop a running test, choose **Cancel**, press **Ctrl+Space** or leave the tab. If another Parley test or call is using audio, finish it where you started it and try again.
