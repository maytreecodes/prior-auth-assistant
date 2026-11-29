"""Versioned prompt files in `prompts/` (CLAUDE.md: prompts are files, not inline strings).

File `prompts/<id>.v<N>.md`. Text above the first section heading is a note for humans.
Sections `## system` and `## user` become messages. Placeholders are `{{name}}`; values are
inserted verbatim in a single pass, so data can never inject new placeholders.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from app.config import REPO_ROOT
from app.ports.llm import ChatMessage, RenderedPrompt, Role

PROMPTS_DIR = REPO_ROOT / "prompts"
_SECTION = re.compile(r"^## (system|user)\s*$", re.MULTILINE)
_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
_TAG = re.compile(r"</?([A-Za-z_]+)>")
_ANY_TAG = re.compile(r"<\s*/?\s*([A-Za-z_]+)\s*>")


class PromptError(Exception):
    pass


@dataclass(frozen=True)
class Prompt:
    prompt_id: str
    version: int
    sections: tuple[tuple[Role, str], ...]

    @property
    def variables(self) -> set[str]:
        return {name for _, text in self.sections for name in _PLACEHOLDER.findall(text)}

    @property
    def delimiters(self) -> set[str]:
        """Tag names the template uses to fence data, e.g. `policy` for <policy>…</policy>."""
        return {name.lower() for _, text in self.sections for name in _TAG.findall(text)}

    def _check_value(self, name: str, value: str) -> None:
        # A value that opens or closes a data fence could smuggle text outside it (design §10).
        for match in _ANY_TAG.finditer(value):
            if match.group(1).lower() in self.delimiters:
                raise PromptError(
                    f"{self.prompt_id}: value for {name!r} contains a data delimiter tag; "
                    "refusing to render (possible prompt injection)"
                )

    def render(self, **values: str) -> RenderedPrompt:
        missing = self.variables - values.keys()
        unknown = values.keys() - self.variables
        if missing:
            raise PromptError(f"{self.prompt_id}: missing variables {sorted(missing)}")
        if unknown:
            raise PromptError(f"{self.prompt_id}: unknown variables {sorted(unknown)}")
        for name, value in values.items():
            self._check_value(name, value)
        messages = tuple(
            ChatMessage(role, _PLACEHOLDER.sub(lambda m: values[m.group(1)], text))
            for role, text in self.sections
        )
        return RenderedPrompt(self.prompt_id, self.version, messages)


def load_prompt(prompt_id: str, version: int, directory: Path = PROMPTS_DIR) -> Prompt:
    path = directory / f"{prompt_id}.v{version}.md"
    if not path.is_file():
        raise PromptError(f"prompt file not found: {path.name}")
    text = path.read_text(encoding="utf-8")
    parts = _SECTION.split(text)
    # parts = [preamble, role1, body1, role2, body2, ...]
    sections: list[tuple[Role, str]] = []
    for i in range(1, len(parts) - 1, 2):
        role: Role = "system" if parts[i] == "system" else "user"
        sections.append((role, parts[i + 1].strip()))
    if not any(role == "system" for role, _ in sections):
        raise PromptError(f"{path.name}: needs a '## system' section")
    if not any(role == "user" for role, _ in sections):
        raise PromptError(f"{path.name}: needs a '## user' section")
    return Prompt(prompt_id, version, tuple(sections))
