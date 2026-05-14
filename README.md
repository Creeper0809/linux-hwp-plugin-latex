# linux-hwp-plugin-latex

External LaTeX to HWPX converter plugin for `linux-hwp`.

## Install

From the main project root:

```bash
pip install -e ./external_plugins/linux-hwp-plugin-latex
```

Then verify plugin discovery:

```bash
python -m linux_hwp.cli plugins list
```

You should see a plugin entry with route `latex->hwpx`.
