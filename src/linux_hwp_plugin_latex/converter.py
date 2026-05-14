from __future__ import annotations

import json
import re
from pathlib import Path

from linux_hwp.errors import LinuxHWPError
from linux_hwp.models import CanonicalDocument, Paragraph, Section, TextRun
from linux_hwp.service import DocumentService


class LatexToHwpxConverter:
    def __init__(self, service: DocumentService | None = None) -> None:
        self.service = service or DocumentService()

    def convert_file(self, input_path: str, output_path: str) -> str:
        source = Path(input_path)
        try:
            text = source.read_text(encoding="utf-8")
            doc = self.parse_latex_to_document(text, source_path=str(source))
            embedded_images = self._resolve_embedded_images(doc.metadata.get("image_refs", ""), source.parent)
            doc.metadata["embedded_images_json"] = json.dumps(embedded_images, ensure_ascii=False)
            result = self.service.save_document(doc, output_path)
            return result.path
        except (OSError, UnicodeDecodeError) as exc:
            raise LinuxHWPError(f"Failed to convert LaTeX file '{input_path}': {exc}") from exc

    def parse_latex_to_document(self, latex_text: str, source_path: str = "latex") -> CanonicalDocument:
        clean_text = self._strip_comments(latex_text)
        lines = clean_text.splitlines()

        output_lines: list[str] = []
        label_map: dict[str, str] = {}
        list_mode: str | None = None
        enumerate_index = 0
        table_count = 0
        figure_count = 0
        image_count = 0
        image_refs: list[str] = []

        idx = 0
        while idx < len(lines):
            raw_line = lines[idx]
            line = raw_line.strip()
            if not line:
                output_lines.append("")
                idx += 1
                continue

            if line.startswith("\\begin{tabular}"):
                block_lines: list[str] = []
                idx += 1
                while idx < len(lines):
                    maybe_end = lines[idx].strip()
                    if maybe_end.startswith("\\end{tabular}"):
                        break
                    block_lines.append(maybe_end)
                    idx += 1

                rows = self._parse_tabular_rows(block_lines)
                table_count += 1
                max_cols = max((len(row) for row in rows), default=0)
                output_lines.append(f"[table {len(rows)}x{max_cols}]")
                for row in rows:
                    output_lines.append(" | ".join(row))

                if idx < len(lines) and lines[idx].strip().startswith("\\end{tabular}"):
                    idx += 1
                continue

            if line.startswith("\\begin{table}"):
                block_lines: list[str] = []
                idx += 1
                while idx < len(lines):
                    maybe_end = lines[idx].strip()
                    if maybe_end.startswith("\\end{table}"):
                        break
                    block_lines.append(maybe_end)
                    idx += 1

                caption = self._extract_first_command_arg(block_lines, "caption")
                label = self._extract_first_command_arg(block_lines, "label")

                tabular_lines = self._extract_environment_block(block_lines, "tabular")
                rows = self._parse_tabular_rows(tabular_lines)
                table_count += 1
                table_ref = f"Table {table_count}"
                if label:
                    label_map[label] = table_ref

                max_cols = max((len(row) for row in rows), default=0)
                output_lines.append(f"[table {len(rows)}x{max_cols}]")
                if caption:
                    output_lines.append(f"{table_ref}. {self._normalize_inline(caption)}")
                for row in rows:
                    output_lines.append(" | ".join(row))

                if idx < len(lines) and lines[idx].strip().startswith("\\end{table}"):
                    idx += 1
                continue

            if line.startswith("\\begin{figure}"):
                block_lines: list[str] = []
                idx += 1
                while idx < len(lines):
                    maybe_end = lines[idx].strip()
                    if maybe_end.startswith("\\end{figure}"):
                        break
                    block_lines.append(maybe_end)
                    idx += 1

                caption = self._extract_first_command_arg(block_lines, "caption")
                label = self._extract_first_command_arg(block_lines, "label")
                block_text = "\n".join(block_lines)
                figure_images = re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", block_text)

                figure_count += 1
                figure_ref = f"Figure {figure_count}"
                if label:
                    label_map[label] = figure_ref

                image_count += len(figure_images)
                image_refs.extend(figure_images)

                output_lines.append(f"[figure {figure_count}]")
                if caption:
                    output_lines.append(f"{figure_ref}. {self._normalize_inline(caption)}")
                for path in figure_images:
                    output_lines.append(f"[image:{path}]")

                if idx < len(lines) and lines[idx].strip().startswith("\\end{figure}"):
                    idx += 1
                continue

            image_paths = re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", line)
            if image_paths:
                image_count += len(image_paths)
                image_refs.extend(image_paths)
                line = re.sub(
                    r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}",
                    lambda m: f"[image:{m.group(1)}]",
                    line,
                )

            if line.startswith("\\begin{itemize}"):
                list_mode = "itemize"
                enumerate_index = 0
                idx += 1
                continue

            if line.startswith("\\begin{enumerate}"):
                list_mode = "enumerate"
                enumerate_index = 0
                idx += 1
                continue

            if line.startswith("\\end{itemize}") or line.startswith("\\end{enumerate}"):
                list_mode = None
                enumerate_index = 0
                idx += 1
                continue

            section_match = re.match(r"\\(section|subsection|subsubsection)\{(.+)\}", line)
            if section_match:
                level, title = section_match.groups()
                prefix = {"section": "#", "subsection": "##", "subsubsection": "###"}[level]
                output_lines.append(f"{prefix} {self._normalize_inline(title)}")
                idx += 1
                continue

            if line.startswith("\\item"):
                content = line[len("\\item") :].strip()
                content = self._normalize_inline(content)
                if list_mode == "enumerate":
                    enumerate_index += 1
                    output_lines.append(f"{enumerate_index}. {content}")
                else:
                    output_lines.append(f"- {content}")
                idx += 1
                continue

            normalized = self._normalize_inline(line)
            normalized = self._resolve_refs(normalized, label_map)
            normalized = re.sub(r"\\(begin|end)\{[^}]+\}", "", normalized).strip()
            if normalized:
                output_lines.append(normalized)
            idx += 1

        output_lines = [self._resolve_refs(line, label_map) for line in output_lines]

        paragraphs = [Paragraph(runs=[TextRun(text=line)]) for line in (output_lines or [""])]
        return CanonicalDocument(
            source_path=source_path,
            sections=[Section(paragraphs=paragraphs)],
            metadata={
                "format": "latex",
                "converter": "latex2hwpx-plugin",
                "table_count": str(table_count),
                "figure_count": str(figure_count),
                "image_count": str(image_count),
                "image_refs": "|".join(image_refs),
            },
        )

    def _extract_first_command_arg(self, lines: list[str], command: str) -> str | None:
        pattern = re.compile(rf"\\{command}(?:\[[^\]]*\])?\{{([^}}]+)\}}")
        for line in lines:
            match = pattern.search(line)
            if match:
                return match.group(1).strip()
        return None

    def _extract_environment_block(self, lines: list[str], env_name: str) -> list[str]:
        block: list[str] = []
        in_env = False
        start = f"\\begin{{{env_name}}}"
        end = f"\\end{{{env_name}}}"

        for line in lines:
            stripped = line.strip()
            if stripped.startswith(start):
                in_env = True
                continue
            if stripped.startswith(end):
                in_env = False
                continue
            if in_env:
                block.append(stripped)
        return block

    def _parse_tabular_rows(self, lines: list[str]) -> list[list[str]]:
        rows: list[list[str]] = []
        for raw_line in lines:
            cleaned = re.sub(r"\\hline", "", raw_line).strip()
            if not cleaned:
                continue

            cleaned = re.sub(r"\\+$", "", cleaned).strip()
            if not cleaned:
                continue

            for raw_row in [part.strip() for part in re.split(r"\\\\", cleaned) if part.strip()]:
                cells = [self._normalize_inline(cell.strip()) for cell in raw_row.split("&")]
                if any(cell for cell in cells):
                    rows.append(cells)
        return rows

    def _strip_comments(self, text: str) -> str:
        stripped_lines: list[str] = []
        for line in text.splitlines():
            line = re.sub(r"(?<!\\)%.*$", "", line)
            stripped_lines.append(line)
        return "\n".join(stripped_lines)

    def _normalize_inline(self, text: str) -> str:
        normalized = text

        normalized = re.sub(r"\$\$(.+?)\$\$", r"[math]\1[/math]", normalized)
        normalized = re.sub(r"\$(.+?)\$", r"[math]\1[/math]", normalized)
        normalized = re.sub(r"\\eqref\{([^}]+)\}", r"[ref:\1]", normalized)
        normalized = re.sub(r"\\ref\{([^}]+)\}", r"[ref:\1]", normalized)

        style_patterns = ["textbf", "textit", "emph", "underline", "textrm", "texttt"]
        for command in style_patterns:
            normalized = re.sub(rf"\\{command}\{{([^{{}}]*)\}}", r"\1", normalized)

        normalized = normalized.replace(r"\\", "\n")
        normalized = normalized.replace(r"\%", "%")
        normalized = normalized.replace(r"\_", "_")
        normalized = normalized.replace(r"\&", "&")
        normalized = normalized.replace(r"\#", "#")
        normalized = normalized.replace("~", " ")

        normalized = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^}]*\})?", "", normalized)
        normalized = re.sub(r"\s+([,.;:!?])", r"\1", normalized)
        normalized = re.sub(r"\s+", " ", normalized).strip()
        return normalized

    def _resolve_refs(self, text: str, label_map: dict[str, str]) -> str:
        return re.sub(r"\[ref:([^\]]+)\]", lambda m: label_map.get(m.group(1), f"ref({m.group(1)})"), text)

    def _resolve_embedded_images(self, refs_raw: str, base_dir: Path) -> list[dict[str, str]]:
        refs = [token.strip() for token in refs_raw.split("|") if token.strip()]
        resolved: list[dict[str, str]] = []

        for ref in refs:
            candidate = self._resolve_image_path(ref, base_dir)
            if not candidate:
                continue

            suffix = candidate.suffix.lower().lstrip(".")
            if suffix not in {"png", "jpg", "jpeg", "gif", "bmp", "webp"}:
                continue

            resolved.append({"path": str(candidate), "format": suffix})

        return resolved

    def _resolve_image_path(self, image_ref: str, base_dir: Path) -> Path | None:
        raw_path = Path(image_ref)
        candidates: list[Path] = []

        if raw_path.is_absolute():
            candidates.append(raw_path)
        else:
            candidates.append(base_dir / raw_path)

        if not raw_path.suffix:
            for ext in [".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"]:
                if raw_path.is_absolute():
                    candidates.append(Path(str(raw_path) + ext))
                else:
                    candidates.append(base_dir / f"{raw_path}{ext}")

        for candidate in candidates:
            if candidate.exists() and candidate.is_file():
                return candidate
        return None
