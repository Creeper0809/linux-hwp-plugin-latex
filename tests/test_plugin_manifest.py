from linux_hwp_plugin_latex.plugin import LatexConversionPlugin


def test_plugin_manifest_and_route() -> None:
    plugin = LatexConversionPlugin()
    assert plugin.manifest.plugin_id == "external.latex2hwpx"
    converters = plugin.get_converters()
    assert len(converters) == 1
    assert converters[0].source_format == "latex"
    assert converters[0].target_format == "hwpx"
