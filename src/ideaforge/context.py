"""Builds the application's parts and connects them. The UI receives one of these."""
from __future__ import annotations

from pathlib import Path

from .core.config import Settings, data_dir
from .core.events import SETTINGS_CHANGED, EventBus
from .core.jobs import JobRunner
from .core.schemas import DiscoveryMode
from .core.secrets import SecretStore
from .database.repository import Repository
from .providers.base import AIProvider
from .providers.claude import ClaudeProvider
from .providers.claude_code import ClaudeCodeProvider
from .providers.ollama import OllamaProvider
from .providers.openrouter import OpenRouterProvider
from .providers.search import SearchHub
from .scheduler.jobs import DiscoveryScheduler
from .services.catalog import CATALOG
from .services.discovery_service import DiscoveryService
from .services.evaluation_service import EvaluationService
from .services.idea_service import IdeaService
from .services.research_service import ResearchService


class AppContext:
    def __init__(self, db_path: Path | None = None, *, secrets: SecretStore | None = None,
                 provider: AIProvider | None = None, search: SearchHub | None = None) -> None:
        self.bus = EventBus()
        self.repo = Repository(db_path or data_dir() / "ideaforge.db")
        self.repo.seed_categories(CATALOG)
        self.settings: Settings = self.repo.load_settings()
        self._retired: list[AIProvider] = []
        self.secrets = secrets or SecretStore()
        self.provider = provider or self._make_provider()
        self._fixed_provider = provider is not None
        self.search = search or SearchHub()
        self.jobs = JobRunner(self.bus)

        def current_provider() -> AIProvider:
            return self.provider

        def current_settings() -> Settings:
            return self.settings

        self.ideas = IdeaService(self.repo, self.bus, current_provider, current_settings)
        self.evaluation = EvaluationService(self.repo, self.bus, current_provider)
        self.discovery = DiscoveryService(
            self.repo, self.bus, current_provider, current_settings, self.ideas, self.evaluation, self.search)
        self.research = ResearchService(
            self.repo, self.bus, current_provider, current_settings, self.ideas, self.evaluation, self.search)
        self.scheduler = DiscoveryScheduler(self.repo, self.bus, self.jobs, self.discovery)

    def _make_provider(self) -> AIProvider:
        match self.settings.ai_provider:
            case "claude":
                return ClaudeProvider(self.settings, self.secrets)
            case "claude_code":
                return ClaudeCodeProvider(self.settings)
            case "openrouter":
                return OpenRouterProvider(self.settings, self.secrets)
        return OllamaProvider(self.settings)

    def reconnect(self) -> None:
        """Rebuild the provider after its API key changed."""
        if not self._fixed_provider:
            self._retired.append(self.provider)
            self.provider = self._make_provider()

    def apply_settings(self, settings: Settings) -> None:
        self.repo.save_settings(settings)
        rebuild = settings != self.settings and not self._fixed_provider
        self.settings = settings
        if rebuild:
            old, new = self.provider, self._make_provider()
            if isinstance(old, OllamaProvider) and isinstance(new, OllamaProvider):
                new.adopt(old)
            # A running job may still hold `old`; it is closed when the app exits.
            self._retired.append(old)
            self.provider = new
        self.bus.emit(SETTINGS_CHANGED)

    # ---- background work the UI can start ----

    def start_discovery(self, mode: DiscoveryMode, category_ids: list[int], count: int) -> bool:
        return self.jobs.submit(
            "discover", "Discovering ideas",
            lambda ctx: self.discovery.discover(ctx, mode, category_ids, count))

    def start_evaluation(self, idea_id: int) -> bool:
        return self.jobs.submit(
            f"evaluate:{idea_id}", "Evaluating idea", lambda ctx: self.evaluation.evaluate(ctx, idea_id))

    def start_research(self, idea_id: int) -> bool:
        return self.jobs.submit(
            f"research:{idea_id}", "Researching idea", lambda ctx: self.research.research(ctx, idea_id))

    def start_search(self, text: str) -> bool:
        return self.jobs.submit(
            "search", "Searching", lambda ctx: self.research.quick_search(ctx, text))

    def close(self) -> None:
        self.scheduler.stop()
        self.jobs.shutdown()
        for provider in (self.provider, *self._retired):
            provider.close()
        self.search.close()
        self.repo.close()
