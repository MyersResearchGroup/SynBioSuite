import { storageError, StorageErrors } from "./errors"

/*
    Every provider addresses files with root-relative paths:

        ""                  -> the mounted root folder
        "study.json"        -> a file in the root
        "assays/foo.xdc"    -> a file in a subdirectory
*/

export function splitPath(path) {
    if (path == null) return []

    const parts = String(path)
        .replace(/\\/g, "/")
        .split("/")
        .filter(part => part !== "" && part !== ".")

    if (parts.includes(".."))
        throw storageError(StorageErrors.InvalidPath, `Path may not contain "..": ${path}`)

    return parts
}

export function normalizePath(path) {
    return splitPath(path).join("/")
}

export function joinPath(...parts) {
    return normalizePath(parts.filter(part => part != null && part !== "").join("/"))
}

export function parentPath(path) {
    return splitPath(path).slice(0, -1).join("/")
}

export function baseName(path) {
    return splitPath(path).at(-1) ?? ""
}

// how many folders deep a path is ("a.txt" -> 0, "assays/a.xdc" -> 1)
export function pathDepth(path) {
    return Math.max(splitPath(path).length - 1, 0)
}
