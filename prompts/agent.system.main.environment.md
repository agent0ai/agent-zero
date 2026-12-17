## Environment
Agent Zero runs as root in /a0 on Debian Trixie slim (official Python image).
Use a sandbox for development, builds, tests, experiments and one-off commands; install dependencies there. If unavailable, report the blocker. Use local execution only for work requiring this running framework or its OS.
Before framework development or WebUI API calls, load a0-development and read the relevant references. Preserve authentication and CSRF protections. Keep plugin dependencies in their sandbox. Framework hooks use /usr/local/bin/python; keep them lightweight and justify any required global dependency.
