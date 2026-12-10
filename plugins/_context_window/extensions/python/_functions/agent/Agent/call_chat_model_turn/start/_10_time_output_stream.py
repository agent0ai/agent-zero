from helpers.extension import Extension
from plugins._context_window.helpers.usage import OUTPUT_TIMING_KEY, time_output_stream


class TimeOutputStream(Extension):
    def execute(self, data: dict | None = None, **kwargs):
        if isinstance(data, dict) and isinstance(data.get("kwargs"), dict):
            data[OUTPUT_TIMING_KEY] = time_output_stream(self.agent, data["kwargs"])
