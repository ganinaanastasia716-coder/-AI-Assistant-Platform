import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional


class SkillsManager:
    """Discovers and manages agent instructions stored as SKILL.md files."""

    def __init__(self, skills_dir: Optional[str] = None, max_skills_per_request: int = 2):
        self.skills_dir = (
            Path(skills_dir)
            if skills_dir is not None
            else Path(__file__).resolve().parent / "skills"
        )
        self.skills_dir.mkdir(parents=True, exist_ok=True)
        self.max_skills_per_request = max(1, max_skills_per_request)

    def list_skills(self, agent: Optional[str] = None) -> List[Dict[str, Any]]:
        skills = []
        for path in sorted(self.skills_dir.glob("**/SKILL.md")):
            relative = path.relative_to(self.skills_dir)
            if len(relative.parts) < 3:
                continue

            metadata, instruction = self._read(path)
            skill_agent = metadata.get("agent", relative.parts[0])
            if agent and skill_agent != agent:
                continue

            category = metadata.get("category", relative.parts[-2])
            skill_id = f"{relative.parts[0]}/{relative.parts[-2]}"
            skills.append({
                "id": skill_id,
                "name": metadata.get("name", category.replace("_", " ").title()),
                "agent": skill_agent,
                "category": category,
                "description": metadata.get("description", ""),
                "keywords": metadata.get("keywords", []),
                "enabled": metadata.get("enabled", True),
                "default": metadata.get("default", False),
                "instruction": instruction,
            })
        return skills

    def get_skill(self, skill_id: str) -> Dict[str, Any]:
        for skill in self.list_skills():
            if skill["id"] == skill_id:
                return skill
        raise KeyError(f"Навык не найден: {skill_id}")

    def select_for_request(
        self,
        agent: str,
        request: str,
    ) -> List[Dict[str, Any]]:
        request_text = request.casefold()
        skills = [
            skill for skill in self.list_skills(agent)
            if skill["enabled"]
        ]
        scored = []
        for skill in skills:
            score = sum(
                1 for keyword in skill["keywords"]
                if keyword and keyword.casefold() in request_text
            )
            if score:
                scored.append((score, skill))

        if scored:
            scored.sort(key=lambda item: (-item[0], item[1]["id"]))
            return [
                skill for _, skill in scored[:self.max_skills_per_request]
            ]

        defaults = [skill for skill in skills if skill["default"]]
        return defaults[:1]

    def build_context(self, agent: str, request: str) -> str:
        return self.render_context(self.select_for_request(agent, request))

    @staticmethod
    def render_context(selected: List[Dict[str, Any]]) -> str:
        if not selected:
            return ""

        sections = ["Инструкции выбранных Agent Skills:"]
        for skill in selected:
            sections.append(
                f"### {skill['name']}\n{skill['instruction']}"
            )
        return "\n\n".join(sections)

    def create_skill(
        self,
        agent: str,
        category: str,
        name: str,
        description: str,
        instruction: str,
        keywords: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        agent_slug = self._slug(agent)
        category_slug = self._slug(category)
        name = self._required_text(name, "name")
        description = self._required_text(description, "description")
        instruction = self._required_text(instruction, "instruction")
        if not agent_slug or not category_slug:
            raise ValueError("Укажите допустимые agent и category.")

        path = self.skills_dir / agent_slug / category_slug / "SKILL.md"
        if path.exists():
            raise ValueError("Навык с такой категорией уже существует у агента.")

        metadata = {
            "name": name,
            "agent": agent_slug,
            "category": category_slug,
            "description": description,
            "keywords": self._clean_keywords(keywords or []),
            "enabled": True,
            "default": False,
        }
        self._write(path, metadata, instruction)
        return self.get_skill(f"{agent_slug}/{category_slug}")

    def update_skill(
        self,
        skill_id: str,
        name: Optional[str] = None,
        description: Optional[str] = None,
        instruction: Optional[str] = None,
        enabled: Optional[bool] = None,
        keywords: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        current = self.get_skill(skill_id)
        path = self._path_for_id(skill_id)
        metadata = {
            "name": current["name"] if name is None else self._required_text(name, "name"),
            "agent": current["agent"],
            "category": current["category"],
            "description": (
                current["description"]
                if description is None
                else self._required_text(description, "description")
            ),
            "keywords": (
                current["keywords"]
                if keywords is None
                else self._clean_keywords(keywords)
            ),
            "enabled": current["enabled"] if enabled is None else bool(enabled),
            "default": current["default"],
        }
        self._write(
            path,
            metadata,
            current["instruction"] if instruction is None
            else self._required_text(instruction, "instruction"),
        )
        return self.get_skill(skill_id)

    def _path_for_id(self, skill_id: str) -> Path:
        self.get_skill(skill_id)
        parts = skill_id.split("/")
        if len(parts) != 2:
            raise KeyError(f"Навык не найден: {skill_id}")
        path = self.skills_dir / parts[0] / parts[1] / "SKILL.md"
        if not path.exists():
            raise KeyError(f"Навык не найден: {skill_id}")
        return path

    @staticmethod
    def _required_text(value: str, field: str) -> str:
        normalized = str(value).strip()
        if not normalized:
            raise ValueError(f"{field} не может быть пустым.")
        return normalized

    @staticmethod
    def _clean_keywords(keywords: List[str]) -> List[str]:
        return list(dict.fromkeys(
            str(keyword).strip()
            for keyword in keywords
            if str(keyword).strip()
        ))

    @staticmethod
    def _slug(value: str) -> str:
        slug = re.sub(r"[^\w-]+", "_", str(value).strip().casefold())
        return slug.strip("_-")

    def _read(self, path: Path):
        content = path.read_text(encoding="utf-8")
        lines = content.splitlines()
        if not lines or lines[0] != "---":
            return {}, content.strip()

        try:
            closing_delimiter = lines.index("---", 1)
        except ValueError:
            return {}, content.strip()
        frontmatter = lines[1:closing_delimiter]
        instruction = "\n".join(lines[closing_delimiter + 1:])
        metadata = {}
        for line in frontmatter:
            key, separator, raw_value = line.partition(":")
            if not separator:
                continue
            key = key.strip()
            raw_value = raw_value.strip()
            try:
                value = json.loads(raw_value)
            except json.JSONDecodeError:
                value = raw_value.strip('"').strip("'")
            if key == "enabled":
                value = str(value).casefold() == "true"
            elif key == "default":
                value = str(value).casefold() == "true"
            elif key == "keywords" and not isinstance(value, list):
                value = [item.strip() for item in str(value).split(",") if item.strip()]
            metadata[key] = value
        return metadata, instruction.strip()

    @staticmethod
    def _write(path: Path, metadata: Dict[str, Any], instruction: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fields = (
            "name", "agent", "category", "description", "keywords",
            "enabled", "default",
        )
        lines = [
            f"{field}: {json.dumps(metadata[field], ensure_ascii=False)}"
            for field in fields
        ]
        content = "---\n" + "\n".join(lines) + "\n---\n\n"
        content += instruction.strip() + "\n"
        path.write_text(content, encoding="utf-8")
