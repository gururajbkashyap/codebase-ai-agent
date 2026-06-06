from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.dependencies import get_redis
from app.utils.logger import get_logger
import networkx as nx

logger = get_logger(__name__)
router = APIRouter(prefix="/graph", tags=["graph"])


class GraphResponse(BaseModel):
    repo_full_name: str
    nodes: list[dict]
    edges: list[dict]
    circular_dependencies: list[list[str]]
    stats: dict


@router.get("/{repo_owner}/{repo_name}", response_model=GraphResponse)
async def get_graph(repo_owner: str, repo_name: str) -> GraphResponse:
    repo_full_name = f"{repo_owner}/{repo_name}"
    redis = get_redis()
    graph_data = redis.get_graph(repo_full_name)

    if not graph_data:
        raise HTTPException(
            status_code=404,
            detail=f"No graph found for {repo_full_name}. Run /ingest first.",
        )

    graph: nx.DiGraph = nx.node_link_graph(graph_data)

    nodes = [
        {
            "id": node,
            "label": node.split("/")[-1],
            "language": data.get("language", "unknown"),
            "function_count": data.get("function_count", 0),
            "class_count": data.get("class_count", 0),
        }
        for node, data in graph.nodes(data=True)
    ]

    edges = [
        {"from": src, "to": dst}
        for src, dst in graph.edges()
    ]

    try:
        cycles = list(nx.simple_cycles(graph))
    except Exception:
        cycles = []

    # Also pull call graph stats if available
    call_graph_data = redis.get_call_graph(repo_full_name)
    call_graph_stats = {}
    if call_graph_data:
        try:
            cg = nx.node_link_graph(call_graph_data)
            call_graph_stats = {
                "function_nodes": cg.number_of_nodes(),
                "call_edges": cg.number_of_edges(),
            }
        except Exception:
            pass

    stats = {
        "total_files": graph.number_of_nodes(),
        "total_imports": graph.number_of_edges(),
        "circular_dependency_count": len(cycles),
        "most_imported": _most_imported(graph),
        "call_graph": call_graph_stats,
    }

    return GraphResponse(
        repo_full_name=repo_full_name,
        nodes=nodes,
        edges=edges,
        circular_dependencies=cycles[:10],  # cap at 10
        stats=stats,
    )


def _most_imported(graph: nx.DiGraph) -> list[dict]:
    in_degrees = sorted(graph.in_degree(), key=lambda x: x[1], reverse=True)
    return [{"file": node, "imported_by": deg} for node, deg in in_degrees[:5]]
