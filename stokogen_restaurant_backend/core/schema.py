"""drf-spectacular hooks."""


def uuid_path_ids(result, generator, request, public):
    """Every model in the project uses a UUID primary key, so path ids are UUIDs."""
    for path in result.get("paths", {}).values():
        for operation in path.values():
            for parameter in operation.get("parameters", []) if isinstance(operation, dict) else []:
                if parameter.get("in") == "path" and parameter.get("name") == "id":
                    parameter["schema"] = {"type": "string", "format": "uuid"}
    return result
