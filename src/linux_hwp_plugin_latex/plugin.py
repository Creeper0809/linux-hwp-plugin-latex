from __future__ import annotations

from typing import TYPE_CHECKING

from linux_hwp.plugins.base import AdapterPlugin, DocumentConverter, PluginManifest

from .converter import LatexToHwpxConverter

if TYPE_CHECKING:
    from linux_hwp.service import DocumentService


class _LatexToHwpxRoute(DocumentConverter):
    source_format = "latex"
    target_format = "hwpx"

    def convert_file(self, input_path: str, output_path: str, service: "DocumentService") -> str:
        return LatexToHwpxConverter(service=service).convert_file(input_path, output_path)


class LatexConversionPlugin(AdapterPlugin):
    manifest = PluginManifest(
        plugin_id="external.latex2hwpx",
        name="External LaTeX to HWPX Converter",
        version="0.1.0",
        requires_plugins=["core.hwpx"],
        provides_formats=["latex->hwpx"],
    )

    def get_adapters(self) -> dict:
        return {}

    def get_converters(self) -> list[DocumentConverter]:
        return [_LatexToHwpxRoute()]
