from __future__ import annotations

from src.agents.base import BaseAgent
from src.tools.dependency_tools import (
    extract_catalog_dependencies,
    parse_definition_dependencies,
)


class DependencyMappingAgent(BaseAgent):
    agent_name = "dependency_mapping_agent"

    def run(self, objects):
        """Return deterministic catalog edges plus conservative DDL-derived edges."""
        object_count = len(objects) if hasattr(objects, "__len__") else 0
        self.logger.info(f"Starting dependency mapping for {object_count} objects")
        try:
            exact_edges = extract_catalog_dependencies(objects)
            definition_edges = parse_definition_dependencies(objects)
            edges = exact_edges + definition_edges
            self.logger.info(
                f"Completed dependency mapping with {len(edges)} edges "
                f"(catalog={len(exact_edges)}, definition={len(definition_edges)})"
            )
            return edges
        except Exception:
            self.logger.error("Dependency mapping failed")
            raise