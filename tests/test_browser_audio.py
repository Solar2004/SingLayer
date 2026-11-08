from singlayer.artwork import safe_cover_url
from singlayer.browser_audio import capture_args, select_stream


def stream(index, name, title="Demo", **kw):
    return {"index": index, "sink": 1, "properties": {"application.name": name, "media.name": title}, **kw}


def test_select_browser_not_desktop_or_other_app():
    sinks = [{"index": 1, "monitor_source_name": "speaker.monitor"}]
    selected = select_stream([stream(2, "Brave"), stream(3, "Music player")], sinks)
    assert selected == {"index": 2, "device": "speaker.monitor"}
    args = capture_args(selected)
    assert "--monitor-stream=2" in args
    assert "--latency-msec=40" in args
    assert not any("DEFAULT" in a for a in args)
    assert select_stream([stream(2, "Brave", corked=True)], sinks) is None
    assert select_stream([stream(2, "Music player")], sinks) is None
    assert select_stream([stream(2, "Brave"), stream(3, "Firefox")], sinks) is None
    assert select_stream([stream(2, "Brave"), stream(3, "Firefox", "Other")], sinks, "Demo")["index"] == 2


def test_artwork_rejects_private_arbitrary_and_credential_urls():
    assert safe_cover_url("https://i1.sndcdn.com/artworks-demo.jpg")
    for url in (
        "http://i1.sndcdn.com/a",
        "https://localhost/a",
        "file:///tmp/a",
        "https://i1.sndcdn.com.evil.test/a",
        "https://user@i1.sndcdn.com/a",
        "https://i1.sndcdn.com:8443/a",
    ):
        assert safe_cover_url(url) is None


def test_real_pactl_monitor_source_key():
    sinks = [{"index": 1, "monitor_source": "alsa_output.example.monitor"}]
    assert select_stream([stream(7, "Brave")], sinks) == {"index": 7, "device": "alsa_output.example.monitor"}


def native_node(serial, name="Brave", media_class="Stream/Output/Audio", state="running", mute=False):
    return {"type": "PipeWire:Interface:Node", "info": {"state": state,
            "props": {"object.serial": serial, "application.name": name, "media.class": media_class},
            "params": {"Props": [{"mute": mute}]}}}


def test_native_pipewire_captures_browser_only_with_no_device_fallback():
    from singlayer.browser_audio import capture_command, select_pipewire_stream

    target = select_pipewire_stream([native_node(12157), native_node(42, media_class="Audio/Source")])
    assert target == {"backend": "pipewire", "serial": 12157}
    command = capture_command(target)
    assert command[0] == "pw-record"
    assert command[command.index("--target") + 1] == "12157"
    properties = command[command.index("--properties") + 1]
    assert "node.dont-fallback=true" in properties
    assert "node.dont-reconnect=true" in properties
    assert select_pipewire_stream([native_node(1), native_node(2, "Firefox")]) is None
    assert select_pipewire_stream([native_node(1, state="idle")]) is None
    assert select_pipewire_stream([native_node(1, mute=True)]) is None
    assert select_pipewire_stream([native_node(1, media_class="Audio/Source")]) is None


def test_explicit_browser_disambiguates_but_never_mix_two_brave_streams():
    from singlayer.browser_audio import select_pipewire_stream

    objects = [native_node(1), native_node(2, "Vivaldi"), native_node(3, "Chromium")]
    assert select_pipewire_stream(objects) is None
    assert select_pipewire_stream(objects, browser="Brave") == {"backend": "pipewire", "serial": 1}
    assert select_pipewire_stream([native_node(1), native_node(2)], browser="Brave") is None
    sinks = [{"index": 1, "monitor_source_name": "speaker.monitor"}]
    assert select_stream([stream(1, "Brave"), stream(2, "Vivaldi")], sinks, browser="Brave")["index"] == 1


def test_isolation_failure_names_the_audible_browsers():
    from singlayer.browser_audio import audible_browsers, isolation_message

    inputs = [stream(1, "Brave"), stream(2, "Vivaldi"), stream(3, "Music player"), stream(4, "Firefox", corked=True)]
    names = audible_browsers(inputs, [native_node(9, "Chromium"), native_node(10, "Brave", state="idle"),
                                      native_node(11, "brave")])
    assert names == ["Brave", "Chromium", "Vivaldi"]
    assert audible_browsers({"bad": 1}, [None]) == []
    message = isolation_message(names)
    assert "3 navegadores" in message and "Vivaldi" in message and "elige el navegador" in message
    assert "ningún navegador" in isolation_message([])
    assert "Vivaldi" in isolation_message(["Vivaldi"], browser="Brave")
    assert "no suena" in isolation_message([], browser="Brave")
    # A chosen browser that is audible failed for another reason: no advice to choose again.
    assert isolation_message(["Brave", "Vivaldi"], browser="Brave") == "No se puede aislar el audio del navegador"
    assert isolation_message(["Brave"]) == "No se puede aislar el audio del navegador"
