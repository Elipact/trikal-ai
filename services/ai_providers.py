"""Automated AI providers for the gateway (services/ai_gateway.py). Chosen by the owner: Claude.

Nothing in this module decides whether anything is sent. `ai_gateway.send` checks the owner's
policy (automated sending on, purpose allowed) and the monthly budget first, and only then calls
`send()` here. Credentials are read by the Anthropic SDK from the environment (ANTHROPIC_API_KEY)
or from an `ant auth login` profile; this project never stores or logs a key.
"""
from __future__ import annotations

MODEL = "claude-opus-5-5"
MAX_TOKENS = 8000            # thinking + answer for one passage or one chart; also the ceiling used for the budget check
EFFORT = "medium"            # the model's own default, written out so a change of default does not change cost silently
# US dollars per token (input, output), Anthropic first-party prices as of 2026-11. A model not in the
# table is charged at the highest price listed, so the ledger errs towards spending too much, not too little.
PRICES = {"claude-opus-5-5": (4.0e-6, 20.0e-6), "claude-opus-4-8": (5.0e-6, 25.0e-6),
          "claude-fable-5-2": (8.0e-6, 40.0e-6)}
WORST_PRICE = max(PRICES.values())
PRICE_CURRENCY = "USD"


class ProviderError(RuntimeError):
    """A reply that cannot be used. `cost` is what the attempt was billed, so the ledger still counts it."""

    def __init__(self, message: str, cost: float) -> None:
        super().__init__(message)
        self.cost = cost


class ProviderRefused(ProviderError):
    """The model declined the request (stop_reason 'refusal')."""


class ProviderIncomplete(ProviderError):
    """The reply was cut off before it finished."""


def _price(model: str | None) -> tuple[float, float]:
    return PRICES.get(model or "", WORST_PRICE)


def _cost(response) -> float:
    """Dollars for one response. With server-side fallbacks the top-level usage covers only the attempt
    that produced the message, so every attempt listed in usage.iterations is added up instead."""
    usage = response.usage
    rows = [it for it in (getattr(usage, "iterations", None) or [])
            if getattr(it, "input_tokens", None) is not None and getattr(it, "output_tokens", None) is not None]
    if not rows:
        rows = [usage]
    total = 0.0
    for it in rows:
        p_in, p_out = _price(getattr(it, "model", None) or getattr(response, "model", None))
        cached = (getattr(it, "cache_read_input_tokens", 0) or 0) + (getattr(it, "cache_creation_input_tokens", 0) or 0)
        total += (it.input_tokens + cached) * p_in + it.output_tokens * p_out
    return round(total, 6)


class ClaudeProvider:
    name = "claude"
    key_name = "anthropic"
    model = MODEL
    currency = PRICE_CURRENCY
    config: dict = {}

    def configure(self, config: dict) -> None:
        self.config = dict(config or {})

    def has_credentials(self) -> bool:
        """A key from the Setup tab or ANTHROPIC_API_KEY (or a client given directly, in tests)."""
        if self._fixed:
            return True
        from services import keystore
        return bool(keystore.CURRENT.get("anthropic"))

    def __init__(self, client=None) -> None:
        self._client = client            # created on first use, so importing this module never needs credentials
        self._fixed = client is not None
        self._key = None

    def _get_client(self):
        """A key entered in Setup wins; otherwise the SDK's own lookup (ANTHROPIC_API_KEY, `ant` profile)."""
        if self._fixed:
            return self._client
        from services import keystore
        key = keystore.CURRENT.get("anthropic")
        if self._client is None or key != self._key:
            import anthropic
            self._client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
            self._key = key
        return self._client

    def estimate_cost(self, prompt: str) -> float:
        """An upper bound, worked out without contacting the provider: every character counted as a token
        (real counts are lower) and the full output ceiling at the highest price."""
        p_in, _ = WORST_PRICE
        return round(len(prompt) * p_in + MAX_TOKENS * WORST_PRICE[1], 6)

    def send(self, prompt: str) -> tuple[str, float]:
        response = self._get_client().beta.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            output_config={"effort": EFFORT},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": prompt}],
        )
        cost = _cost(response)
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            raise ProviderRefused(f"declined by the model (category {getattr(details, 'category', None)})", cost)
        if response.stop_reason == "max_tokens":
            raise ProviderIncomplete(f"the reply was cut off at {MAX_TOKENS} tokens", cost)
        text = "".join(b.text for b in response.content if getattr(b, "type", None) == "text")
        return text, cost
