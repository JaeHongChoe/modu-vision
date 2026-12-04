"""Actual original entry imports, stopped before any server body or network bind."""
from pathlib import Path
import os,runpy,sys
import pytest

ROOT=Path(os.environ.get('FROZEN_CANONICAL_SOURCE_ROOT',str(Path(__file__).resolve().parents[2])))
ENTRY=Path(os.environ.get('FROZEN_CANONICAL_ENTRY',str(ROOT/'scripts/frozen_backend_entry.py')))


def test_canonical_main_callable_preserves_ordinary_arguments_and_return(monkeypatch):
    from backend import main
    seen=[];arguments=['owned-main','--port','0','--project-dir','owned-isolated-project']
    monkeypatch.setattr(sys,'argv',arguments[:]);monkeypatch.setattr(main,'run_server',lambda:seen.append(tuple(sys.argv)))
    assert callable(getattr(main,'main',None)), 'Canonical original startup callable is missing'
    assert main.main()is None and seen==[tuple(arguments)]and sys.argv==arguments
