"""Point ComfyUI's own missing-models Download button at the server.

The stock button is a plain ``<a download target="_blank">`` that leaves the
file to the browser's downloads folder. This extension rewrites that click into
a comfyui-model-downloader job, so the file lands in the right ``models/``
subfolder and progress shows in the page. If the downloader cannot resolve the
model, the click falls through to the stock browser behaviour.

Ships no nodes.
"""

WEB_DIRECTORY = "./web"
NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

__all__ = ["WEB_DIRECTORY", "NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
