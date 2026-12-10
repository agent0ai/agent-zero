from helpers import images
from helpers.extension import Extension
from helpers.secrets import get_secrets_manager


class MaskHistoryContent(Extension):

    def execute(self, **kwargs):
        if not self.agent:
            return

        # Get content data from kwargs
        content_data = kwargs.get("content_data")
        if not content_data:
            return

        try:
            secrets_mgr = get_secrets_manager(self.agent.context)

            # Mask the content before adding to history
            content_data["content"] = self._mask_content(content_data["content"], secrets_mgr)
        except Exception as e:
            # If masking fails, proceed without masking
            pass

    def _mask_content(self, content, secrets_mgr):
        """Recursively mask secrets in message content."""
        if isinstance(content, str):
            return secrets_mgr.mask_values(content)
        elif isinstance(content, list):
            return [self._mask_content(item, secrets_mgr) for item in content]
        elif isinstance(content, dict):
            # A local image ref names a file and reaches models only as image data; masking it breaks the path.
            if content.get("type") == "image_url" and images.is_local_ref(images.get_image_url(content)):
                return content
            return {k: self._mask_content(v, secrets_mgr) for k, v in content.items()}
        else:
            # For other types, return as-is
            return content
