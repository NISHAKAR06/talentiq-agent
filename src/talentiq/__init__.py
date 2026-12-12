"""TalentIQ (`talentiq-agent`) OOP LangGraph package."""

from talentiq.core.schemas import MarketBrief
from talentiq.graph.workflow import TalentIQWorkflow, build_talentiq_graph

__version__ = "0.1.0"
__all__ = ["__version__", "MarketBrief", "TalentIQWorkflow", "build_talentiq_graph"]
