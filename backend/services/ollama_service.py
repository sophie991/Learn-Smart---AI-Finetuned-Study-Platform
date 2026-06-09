import json
import os
from typing import Any, Dict, List, Optional, Union

import requests

from core.config import OLLAMA_BASE_URL, OLLAMA_MODEL


class OllamaService:
    """Service for communicating with Ollama LLM."""

    def __init__(self, model: str = None, base_url: str = None):
        self.base_url = base_url or OLLAMA_BASE_URL
        self.model = model or OLLAMA_MODEL
        self.model_chat = os.getenv("OLLAMA_MODEL_CHAT", self.model)
        self.model_quiz = os.getenv("OLLAMA_MODEL_QUIZ", self.model)
        self.model_planner = os.getenv("OLLAMA_MODEL_PLANNER", self.model)
        self.timeout = int(os.getenv("OLLAMA_TIMEOUT", "300"))

    def is_available(self) -> bool:
        """Check if Ollama HTTP server is reachable."""
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=5)
            return response.status_code == 200
        except Exception:
            return False

    def resolve_model(self, preferred: Optional[str] = None) -> Optional[str]:
        """Pick an installed model matching preferred name, or the first available."""
        preferred = preferred or self.model
        models = self.list_models()
        if not models:
            return None
        for name in models:
            if name == preferred or name.split(":")[0] == preferred.split(":")[0]:
                return name
            if name.startswith(f"{preferred}:"):
                return name
        return models[0]

    def is_ready(self, model: Optional[str] = None) -> bool:
        """True when Ollama is up and a usable model is installed."""
        return self.is_available() and self.resolve_model(model) is not None

    def list_models(self) -> List[str]:
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=5)
            if response.status_code != 200:
                return []
            data = response.json()
            return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        except Exception:
            return []

    def health_status(self) -> Dict[str, Any]:
        available = self.is_available()
        models = self.list_models() if available else []
        configured = self.model
        active = self.resolve_model(configured) if available else None
        return {
            "available": available,
            "base_url": self.base_url,
            "model": configured,
            "active_model": active,
            "models": models,
            "model_ready": active is not None,
            "chat_model": self.resolve_model(self.model_chat) or self.model_chat,
            "quiz_model": self.resolve_model(self.model_quiz) or self.model_quiz,
            "planner_model": self.resolve_model(self.model_planner) or self.model_planner,
            "setup_hint": (
                f"Run: ollama pull {configured}"
                if available and not active else None
            ),
        }

    def generate(
        self,
        prompt: str,
        temperature: float = 0.7,
        top_p: float = 0.9,
        model: Optional[str] = None,
        timeout: Optional[int] = None,
        keep_alive: Optional[str] = None,
        num_predict: Optional[int] = None,
    ) -> str:
        """Generate response from Ollama completion API."""
        resolved = self.resolve_model(model or self.model)
        if not resolved:
            raise Exception(
                f"No Ollama model installed. Run: ollama pull {model or self.model}"
            )
        url = f"{self.base_url}/api/generate"
        options: Dict[str, Any] = {"temperature": temperature, "top_p": top_p}
        if num_predict is not None:
            options["num_predict"] = num_predict
        payload = {
            "model": resolved,
            "prompt": prompt,
            "stream": False,
            "keep_alive": keep_alive or os.getenv("OLLAMA_KEEP_ALIVE", "30m"),
            "options": options,
        }

        try:
            response = requests.post(url, json=payload, timeout=timeout or self.timeout)
            if response.status_code != 200:
                raise Exception(f"Ollama Error: {response.text}")
            data = response.json()
            return data.get("response", "").strip()
        except requests.exceptions.Timeout:
            raise Exception("Ollama request timeout - service may be busy")
        except requests.exceptions.ConnectionError:
            raise Exception(f"Cannot connect to Ollama at {self.base_url}")
        except Exception as e:
            raise Exception(f"Ollama Error: {str(e)}")

    def chat_messages(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        model: Optional[str] = None,
        timeout: Optional[int] = None,
        keep_alive: Optional[str] = None,
        num_predict: Optional[int] = None,
    ) -> str:
        """Multi-turn chat via Ollama /api/chat."""
        resolved = self.resolve_model(model or self.model_chat)
        if not resolved:
            raise Exception(
                f"No Ollama model installed. Run: ollama pull {model or self.model_chat}"
            )
        url = f"{self.base_url}/api/chat"
        options: Dict[str, Any] = {"temperature": temperature}
        if num_predict is not None:
            options["num_predict"] = num_predict
        payload = {
            "model": resolved,
            "messages": messages,
            "stream": False,
            "keep_alive": keep_alive or os.getenv("OLLAMA_KEEP_ALIVE", "30m"),
            "options": options,
        }
        try:
            response = requests.post(url, json=payload, timeout=timeout or self.timeout)
            if response.status_code != 200:
                raise Exception(f"Ollama chat error: {response.text}")
            data = response.json()
            return (data.get("message") or {}).get("content", "").strip()
        except requests.exceptions.Timeout:
            raise Exception("Ollama request timeout - service may be busy")
        except requests.exceptions.ConnectionError:
            raise Exception(f"Cannot connect to Ollama at {self.base_url}")

    def generate_response(self, prompt: str, context: str = "", temperature: float = 0.7) -> str:
        full_prompt = prompt
        if context:
            full_prompt = f"Context:\n{context}\n\n{prompt}"
        return self.generate(full_prompt, temperature=temperature)

    @staticmethod
    def _extract_json_block(response: str) -> Any:
        text = response.strip()
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].split("```")[0].strip()

        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        for opener, closer in (("[", "]"), ("{", "}")):
            start = text.find(opener)
            if start < 0:
                continue
            depth = 0
            in_string = False
            escape = False
            for i in range(start, len(text)):
                ch = text[i]
                if in_string:
                    if escape:
                        escape = False
                    elif ch == "\\":
                        escape = True
                    elif ch == '"':
                        in_string = False
                    continue
                if ch == '"':
                    in_string = True
                elif ch == opener:
                    depth += 1
                elif ch == closer:
                    depth -= 1
                    if depth == 0:
                        return json.loads(text[start:i + 1])
        raise json.JSONDecodeError("No JSON found", text, 0)

    def generate_json(
        self,
        prompt: str,
        temperature: float = 0.3,
        model: Optional[str] = None,
        timeout: Optional[int] = None,
        prefer_chat: bool = True,
        keep_alive: Optional[str] = None,
        num_predict: Optional[int] = None,
    ) -> Union[Dict[str, Any], List[Any]]:
        json_hint = "\n\nReturn ONLY valid JSON (no markdown, no commentary)."
        resolved = self.resolve_model(model or self.model)
        is_lora = bool(resolved and "aistudy" in resolved)
        predict = num_predict if num_predict is not None else (2048 if is_lora else None)
        alive = keep_alive or os.getenv("OLLAMA_KEEP_ALIVE", "30m")
        if prefer_chat:
            try:
                response = self.chat_messages(
                    [{"role": "user", "content": prompt + json_hint}],
                    temperature=temperature,
                    model=model,
                    timeout=timeout,
                    keep_alive=alive,
                    num_predict=predict,
                )
                result = self._extract_json_block(response)
                if isinstance(result, (dict, list)):
                    return result
            except Exception:
                pass
        response = self.generate(
            prompt + json_hint,
            temperature,
            model=model,
            timeout=timeout,
            keep_alive=alive,
            num_predict=predict,
        )
        try:
            result = self._extract_json_block(response)
            if isinstance(result, (dict, list)):
                return result
            raise ValueError("Expected JSON object or array")
        except (json.JSONDecodeError, ValueError) as e:
            raise Exception(f"Failed to parse JSON from response: {response[:200]}") from e

    def generate_questions(
        self,
        topic: str,
        difficulty: str = "medium",
        count: int = 5,
    ) -> List[Dict[str, Any]]:
        prompt = f"""Generate {count} multiple choice questions about: {topic}
Difficulty: {difficulty}

Return ONLY a JSON array. Each question needs: id, question, options (4 items with id A-D and text), correct_answer, explanation."""
        try:
            result = self.generate_json(prompt, temperature=0.5, model=self.model_quiz)
            if isinstance(result, list):
                return result
            return result.get("questions", [])
        except Exception:
            return []

    def _ai_extract_syllabus(self, text: str) -> Dict[str, Any]:
        prompt = f"""Analyze this course syllabus and extract structured information.
Return ONLY valid JSON with keys:
- weeks: array of {{number, content, readings, assignment, due_date}}
- assignments: array of strings
- exams: array of {{name, date, type}}
- topics: array of strings
- total_weeks: number

Syllabus:
{text[:6000]}"""
        return self.generate_json(prompt, temperature=0.2)

    def enrich_parsed_syllabus(self, text: str, parsed: Dict[str, Any]) -> Dict[str, Any]:
        """Merge Ollama extraction into rule-based syllabus parse."""
        result = dict(parsed)
        result["ai_enriched"] = False
        if not self.is_available():
            return result

        try:
            ai_data = self._ai_extract_syllabus(text)
        except Exception:
            return result

        if not isinstance(ai_data, dict):
            return result

        result["ai_enriched"] = True

        if not result.get("weeks") and ai_data.get("weeks"):
            result["weeks"] = ai_data["weeks"]
        elif result.get("weeks") and ai_data.get("weeks"):
            by_num = {w.get("number"): w for w in ai_data["weeks"] if w.get("number")}
            for week in result["weeks"]:
                num = week.get("number")
                ai_week = by_num.get(num)
                if not ai_week:
                    continue
                for field in ("content", "readings", "assignment", "due_date"):
                    if not week.get(field) and ai_week.get(field):
                        week[field] = ai_week[field]

        if not result.get("assignments") and ai_data.get("assignments"):
            result["assignments"] = ai_data["assignments"]
        elif ai_data.get("assignments"):
            merged = list(dict.fromkeys(
                list(result.get("assignments") or []) + list(ai_data["assignments"])
            ))
            result["assignments"] = merged

        if not result.get("exams") and ai_data.get("exams"):
            result["exams"] = ai_data["exams"]

        if not result.get("topics") and ai_data.get("topics"):
            result["topics"] = ai_data["topics"]

        if ai_data.get("total_weeks"):
            result["total_weeks"] = max(
                result.get("total_weeks") or 0,
                int(ai_data["total_weeks"]),
            )

        if not result.get("modules"):
            from services.syllabus_parser import SyllabusParser
            result["modules"] = SyllabusParser.extract_course_structure(text)

        result["modules"] = self._filter_modules_with_ai(text, result.get("modules") or [])

        result["weekly_workload"] = parsed.get("weekly_workload") or {}
        return result

    def _filter_modules_with_ai(self, text: str, modules: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Use AI to drop admin/logistics sections that are not teachable modules."""
        from services.syllabus_parser import SyllabusParser

        if not modules:
            return modules
        filtered = [m for m in modules if SyllabusParser._is_valid_module_title(m.get("title", ""))]
        if not self.is_available() or len(filtered) <= 1:
            return filtered or modules[:1]

        brief = []
        for m in filtered[:40]:
            topics = []
            for lesson in m.get("lessons") or []:
                topics.extend(lesson.get("topics") or [])
            brief.append({
                "number": m.get("number"),
                "title": m.get("title", ""),
                "topic_count": len(topics),
            })
        import json
        prompt = f"""You review syllabus module/chapter titles. Keep ONLY substantive teaching units (lectures, weeks, topics to study).

REMOVE titles that are logistics/admin only, such as:
- Online Materials, Resources, References, Bibliography
- Course Policies, Grading, Academic Integrity, Syllabus Overview
- Instructor Info, Office Hours, Communication, Attendance

Modules JSON:
{json.dumps(brief, ensure_ascii=False, indent=2)}

Return ONLY JSON: {{"kept_numbers": [1, 2, 3]}} using the "number" field from modules worth keeping as independent study units."""
        try:
            raw = self.generate_json(prompt, temperature=0.1, model=self.model_planner)
            kept = raw.get("kept_numbers") if isinstance(raw, dict) else None
            if isinstance(kept, list) and kept:
                kept_set = {int(n) for n in kept if str(n).isdigit()}
                ai_filtered = [m for m in filtered if int(m.get("number") or 0) in kept_set]
                if ai_filtered:
                    return ai_filtered
        except Exception:
            pass
        return filtered

    def parse_syllabus_content(self, text: str) -> Dict[str, Any]:
        """Extract course structure from raw text using AI with rule-based fallback."""
        from services.syllabus_parser import SyllabusParser

        rule_parsed = SyllabusParser.parse_text(text)
        return self.enrich_parsed_syllabus(text, rule_parsed)

    def chat(self, messages: list, temperature: float = 0.7) -> str:
        """Chat using native Ollama chat API when possible."""
        ollama_messages = []
        for msg in messages:
            role = msg.get("role", "user")
            if role not in ("user", "assistant", "system"):
                role = "user"
            content = msg.get("content", "")
            if content:
                ollama_messages.append({"role": role, "content": content})

        if not ollama_messages:
            return ""

        try:
            return self.chat_messages(ollama_messages, temperature=temperature)
        except Exception:
            prompt = ""
            for msg in ollama_messages:
                if msg["role"] == "user":
                    prompt += f"User: {msg['content']}\n"
                elif msg["role"] == "assistant":
                    prompt += f"Assistant: {msg['content']}\n"
            prompt += "Assistant:"
            return self.generate(prompt, temperature)


ollama_service = OllamaService()
