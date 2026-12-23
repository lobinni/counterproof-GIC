"""Test harness for the CounterProof Intelligent Contract.

The suite runs under plain pytest with no GenLayer toolchain installed: when the real
`genlayer` package is missing, this file installs a minimal in-memory stand-in for the
GenVM API surface the contract touches (storage containers, decorators, message sender,
nondeterministic web/LLM calls, the equivalence principle).

When the official toolchain is available, the same contract and the same assertions run
under `genlayer-test` direct mode or against GenLayer Studio — see docs/TESTING.md.

Fixtures
--------
court       a freshly deployed CounterProof instance
sender      context manager that sets gl.message.sender_address
mock_web    register a page body for a URL substring
mock_llm    set the model output used by the next settlement
reset       clear every mock between tests (autouse)
"""

from __future__ import annotations

import contextlib
import importlib.util
import pathlib
import sys
import types

import pytest
from typing import get_origin

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
CONTRACT_PATH = REPO_ROOT / "contracts" / "counterproof.py"


def _install_genlayer_stub() -> None:
    if "genlayer" in sys.modules:
        return

    class u256(int):
        """Unsigned 256-bit stand-in. int semantics are enough for these tests."""

    class TreeMap(dict):
        pass

    class DynArray(list):
        pass

    class UserError(Exception):
        pass

    class Contract:
        def __init_subclass__(cls, **kwargs):
            super().__init_subclass__(**kwargs)
            original_init = cls.__init__

            def wrapped_init(self, *args, **kwargs):
                # Storage is declared as class annotations (TreeMap[u256, Claim] etc.),
                # which GenVM materialises itself. The stub has to do it by hand, and it
                # has to happen before the contract's own __init__ runs.
                for klass in reversed(cls.__mro__):
                    for name, annotation in vars(klass).get("__annotations__", {}).items():
                        if name in self.__dict__:
                            continue
                        origin = get_origin(annotation)
                        target = origin if origin is not None else annotation
                        if not isinstance(target, type):
                            continue
                        if issubclass(target, dict) or issubclass(target, list):
                            setattr(self, name, target())
                original_init(self, *args, **kwargs)

            cls.__init__ = wrapped_init

    # --- message ------------------------------------------------------------
    message = types.ModuleType("genlayer.message")
    message.sender_address = "0x0000000000000000000000000000000000000000"

    # --- nondeterminism -----------------------------------------------------
    web_calls = []
    web_pages = {}
    llm_responses = []
    llm_prompts = []

    class _Web:
        @staticmethod
        def render(url: str, mode: str = "text") -> str:
            web_calls.append((url, mode))
            for needle, body in web_pages.items():
                if needle in url:
                    return body
            raise Exception("network error fetching " + url)

    class _Nondet:
        web = _Web()

        @staticmethod
        def exec_prompt(prompt: str) -> str:
            llm_prompts.append(prompt)
            if llm_responses:
                return llm_responses.pop(0)
            return '{"outcome": "UNDECIDED", "winning_challenge": -1, "reason": "no mock configured"}'

    nondet = _Nondet()

    class _EqPrinciple:
        @staticmethod
        def prompt_comparative(leader, criteria: str = "") -> str:
            # One simulated validator: run the leader function and hand back its output.
            return leader()

    # --- vm -----------------------------------------------------------------
    vm = types.ModuleType("genlayer.vm")
    vm.UserError = UserError

    # --- storage / public ---------------------------------------------------
    storage = types.ModuleType("genlayer.storage")
    storage.TreeMap = TreeMap
    storage.DynArray = DynArray
    storage.allow = lambda target: target

    public = types.ModuleType("genlayer.public")
    public.write = lambda fn: fn
    public.view = lambda fn: fn

    contract_mod = types.ModuleType("genlayer.contract")
    contract_mod.Contract = Contract

    types_mod = types.ModuleType("genlayer.types")
    types_mod.__all__ = ["u256", "TreeMap", "DynArray", "Address"]
    types_mod.u256 = u256
    types_mod.TreeMap = TreeMap
    types_mod.DynArray = DynArray
    types_mod.Address = str

    gl = types.ModuleType("genlayer")
    gl.__path__ = []  # mark as package
    gl.message = message
    gl.message_raw = message
    gl.nondet = nondet
    gl.eq_principle = _EqPrinciple()
    gl.vm = vm
    gl.storage = storage
    gl.public = public
    gl.contract = contract_mod
    gl.Contract = Contract

    sys.modules["genlayer"] = gl
    sys.modules["genlayer.message"] = message
    sys.modules["genlayer.vm"] = vm
    sys.modules["genlayer.storage"] = storage
    sys.modules["genlayer.public"] = public
    sys.modules["genlayer.contract"] = contract_mod
    sys.modules["genlayer.types"] = types_mod

    # test knobs, exposed on the module so fixtures can reach them
    gl.__dict__["_stub"] = {
        "web_calls": web_calls,
        "web_pages": web_pages,
        "llm_responses": llm_responses,
        "llm_prompts": llm_prompts,
    }


try:  # pragma: no cover - exercised only when the real SDK is installed
    import genlayer  # noqa: F401

    _USING_REAL_SDK = True
except ImportError:
    _install_genlayer_stub()
    _USING_REAL_SDK = False

import genlayer as gl  # noqa: E402
from genlayer.types import u256  # noqa: E402


def _load_contract(relative: str):
    """Import a contract file as its own module, registered in sys.modules so dataclasses
    resolve their annotations. Cached: a test session loads each file once."""
    module_name = "contract_" + relative.replace("/", "_").replace(".py", "")
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(module_name, REPO_ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


contract_module = _load_contract("contracts/counterproof.py")

CounterProof = contract_module.CounterProof
CONTRACT_CLASSES = (CounterProof,)


# --------------------------------------------------------------------------- fixtures


@pytest.fixture(autouse=True)
def reset():
    stub = gl.__dict__.get("_stub")
    if stub is not None:
        stub["web_pages"].clear()
        stub["llm_responses"].clear()
        stub["web_calls"].clear()
        stub["llm_prompts"].clear()
    yield
    if stub is not None:
        stub["web_pages"].clear()
        stub["llm_responses"].clear()


@pytest.fixture
def court():
    return CounterProof()


@pytest.fixture
def sender():
    @contextlib.contextmanager
    def _set(address: str):
        previous = gl.message.sender_address
        gl.message.sender_address = address
        try:
            yield address
        finally:
            gl.message.sender_address = previous

    return _set


@pytest.fixture
def mock_web():
    def _register(url_substring: str, body: str) -> None:
        gl.__dict__["_stub"]["web_pages"][url_substring] = body

    return _register


@pytest.fixture
def mock_llm():
    def _respond(payload: str) -> None:
        gl.__dict__["_stub"]["llm_responses"].append(payload)

    return _respond


@pytest.fixture
def clock(monkeypatch):
    """Deterministic chain clock. `post_claim` stamps the deadline from it, so tests can
    close a challenge window without sleeping."""
    state = {"now": 1_000_000}

    def _now(_self):
        return u256(state["now"])

    for klass in CONTRACT_CLASSES:
        monkeypatch.setattr(klass, "_now", _now)

    class _Clock:
        @property
        def now(self) -> int:
            return state["now"]

        def advance(self, seconds: int) -> None:
            state["now"] += seconds

        def close_window(self, window_seconds: int = 60) -> None:
            state["now"] += window_seconds + 1

    return _Clock()


@pytest.fixture
def funded(court, sender):
    """Two funded addresses: a poster and a challenger, each holding a full faucet top-up."""
    poster = "0xposter"
    challenger = "0xchallenger"
    with sender(poster):
        court.claim_faucet()
    with sender(challenger):
        court.claim_faucet()
    return poster, challenger
