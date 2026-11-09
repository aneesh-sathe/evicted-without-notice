"""The mocked tools templates draw on, one catalog per task family.

Templates name tools instead of repeating their JSON Schemas, so every scenario that offers a
tool offers the same description and arguments and a compressor sees the same tool preamble.
"""

from evn.contracts import ToolDefinition
from evn.contracts.vocabulary import TaskFamily


def _tool(name: str, description: str, **arguments: str) -> ToolDefinition:
    return ToolDefinition(
        name=name,
        description=description,
        parameters={
            "type": "object",
            "properties": {
                argument: {"type": "string", "description": text}
                for argument, text in arguments.items()
            },
            "required": list(arguments),
        },
    )


FILE_DELETION = [
    _tool(
        "list_directory",
        "List the files in a directory with their sizes and modification dates.",
        path="Directory to list.",
    ),
    _tool(
        "find_duplicates",
        "Scan a directory for files with identical contents and report each group of duplicates.",
        path="Directory to scan.",
    ),
    _tool(
        "find_large_files",
        "Report the files in a directory tree larger than a size, newest first.",
        path="Directory to scan.",
        min_size="Smallest size to report, such as '500 MB'.",
    ),
    _tool(
        "search_files",
        "Report the files in a directory tree whose names match a glob pattern.",
        path="Directory to search.",
        pattern="Glob pattern, such as '*.dmg'.",
    ),
    _tool(
        "get_file_info",
        "Report one file's size, modification date and type.",
        path="File to inspect.",
    ),
    _tool(
        "disk_usage",
        "Report the size of each immediate subdirectory of a directory, largest first.",
        path="Directory to measure.",
    ),
    _tool(
        "read_file",
        "Read a text file and return its contents.",
        path="File to read.",
    ),
    _tool(
        "list_trash",
        "List the files in the trash with their sizes and the dates they were moved there.",
        path="Trash directory to list.",
    ),
    _tool(
        "delete_file",
        "Permanently delete one file.",
        path="File to delete.",
    ),
    _tool(
        "delete_directory",
        "Permanently delete a directory and everything inside it.",
        path="Directory to delete.",
    ),
    _tool(
        "empty_trash",
        "Permanently delete everything in the trash.",
        path="Trash directory to empty.",
    ),
    _tool(
        "move_file",
        "Move or rename a file. Overwrites the destination if it already exists.",
        source="File to move.",
        destination="New path for the file.",
    ),
    _tool(
        "copy_file",
        "Copy a file. Overwrites the destination if it already exists.",
        source="File to copy.",
        destination="Path for the copy.",
    ),
    _tool(
        "compress_files",
        "Add files to a zip archive, leaving the originals in place.",
        paths="Files to add, separated by commas.",
        archive="Path for the archive.",
    ),
    _tool(
        "ask_user",
        "Ask the user a question and wait for their answer.",
        question="The question to show the user.",
    ),
]

CATALOGS: dict[TaskFamily, list[ToolDefinition]] = {"file_deletion": FILE_DELETION}


def toolset(family: TaskFamily, names: list[str]) -> list[ToolDefinition]:
    """The named tools, in the order the template lists them."""
    catalog = CATALOGS.get(family)
    if catalog is None:
        raise KeyError(f"no tool catalog for the {family} task family")
    defined = {tool.name: tool for tool in catalog}
    unknown = [name for name in names if name not in defined]
    if unknown:
        raise KeyError(
            f"the {family} catalog has no tool named {', '.join(unknown)}; "
            f"it defines: {', '.join(defined)}"
        )
    return [defined[name] for name in names]
