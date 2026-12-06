/*
    Errors thrown by storage providers.

    The names mirror the DOMException names the File System Access API already throws,
    so existing checks like `err.name === "NotFoundError"` keep working no matter which
    provider is mounted.
*/

export const StorageErrors = {
    NotFound: "NotFoundError",                  // path does not exist
    TypeMismatch: "TypeMismatchError",          // expected a file, got a directory (or vice versa)
    AlreadyExists: "InvalidModificationError",  // target of a create/rename already exists
    NotAllowed: "NotAllowedError",              // user denied permission
    NotMounted: "InvalidStateError",            // provider has no root mounted
    NotSupported: "NotSupportedError",          // provider can't do this operation
    InvalidPath: "InvalidPathError",            // path is malformed (e.g. contains "..")
}

export function storageError(name, message) {
    const error = new Error(message)
    error.name = name
    return error
}

export function isNotFoundError(error) {
    return error?.name === StorageErrors.NotFound
}
