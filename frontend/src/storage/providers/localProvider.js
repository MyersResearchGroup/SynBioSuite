import { defineProvider, CHROMIUM_BROWSERS } from "../defineProvider"
import { storageError, StorageErrors } from "../errors"
import { splitPath, parentPath, baseName, joinPath } from "../paths"

/*
    Uses a folder on the user's computer through the File System Access API (Chrome / Chromium only).

    The mount target is a FileSystemDirectoryHandle, either straight from showDirectoryPicker() or
    restored from IndexedDB.
*/

export function createLocalProvider() {

    let rootHandle = null

    const requireRoot = () => {
        if (!rootHandle)
            throw storageError(StorageErrors.NotMounted, "Local storage is not mounted")
        return rootHandle
    }

    // walk down from the root one folder at a time
    async function getDirectory(path, { create = false } = {}) {
        let directory = requireRoot()
        for (const part of splitPath(path)) {
            directory = await directory.getDirectoryHandle(part, { create })
        }
        return directory
    }

    async function getFileHandle(path, { create = false } = {}) {
        if (!path)
            throw storageError(StorageErrors.TypeMismatch, "The root folder is not a file")

        const directory = await getDirectory(parentPath(path), { create })
        return directory.getFileHandle(baseName(path), { create })
    }

    // resolves to a file or directory handle, whichever exists at path
    async function getHandle(path) {
        if (!path) return requireRoot()

        const directory = await getDirectory(parentPath(path))
        try {
            return await directory.getFileHandle(baseName(path))
        }
        catch (error) {
            if (error?.name !== StorageErrors.TypeMismatch) throw error
            return directory.getDirectoryHandle(baseName(path))
        }
    }

    async function toEntry(path, handle) {
        if (handle.kind === "directory") {
            return {
                path,
                name: path ? handle.name : rootHandle.name,
                kind: "directory",
            }
        }

        // getFile() only snapshots metadata, it doesn't read the contents
        const file = await handle.getFile()
        return {
            path,
            name: handle.name,
            kind: "file",
            size: file.size,
            lastModified: file.lastModified,
            mimeType: file.type,
        }
    }

    async function ensurePermission(handle) {
        // older Chromium versions don't support permission queries
        if (typeof handle.queryPermission !== "function") return

        const options = { mode: "readwrite" }
        if (await handle.queryPermission(options) === "granted") return
        if (await handle.requestPermission?.(options) === "granted") return

        throw storageError(StorageErrors.NotAllowed, `Permission to edit "${handle.name}" was denied`)
    }

    return defineProvider({
        id: "local",
        label: "Local Drive",
        remote: false,
        supportedBrowsers: CHROMIUM_BROWSERS,

        isSupported: () => typeof window !== "undefined" &&
            typeof window.showDirectoryPicker === "function",

        pickRoot: async () => {
            try {
                return await window.showDirectoryPicker({
                    id: "studies",
                    mode: "readwrite",
                    startIn: "documents"
                })
            }
            catch (error) {
                // user cancelled the picker
                if (error?.name === "AbortError") return null
                throw error
            }
        },

        mount: async directoryHandle => {
            if (directoryHandle?.kind !== "directory")
                throw storageError(StorageErrors.TypeMismatch, "Local storage needs a directory handle to mount")

            await ensurePermission(directoryHandle)
            rootHandle = directoryHandle
            return { name: directoryHandle.name }
        },

        unmount: () => {
            rootHandle = null
        },

        isMounted: () => rootHandle != null,

        getRootName: () => rootHandle?.name ?? null,

        // directory handles can be stored in IndexedDB as-is
        serializeMount: () => rootHandle,

        list: async ({ depth }) => {
            const entries = []

            async function walk(directory, prefix, levelsLeft) {
                for await (const handle of directory.values()) {
                    const path = joinPath(prefix, handle.name)
                    entries.push(await toEntry(path, handle))

                    if (handle.kind === "directory" && levelsLeft > 0)
                        await walk(handle, path, levelsLeft - 1)
                }
            }

            await walk(requireRoot(), "", depth)
            return entries
        },

        stat: async path => toEntry(path, await getHandle(path)),

        read: async path => (await getFileHandle(path)).getFile(),

        write: async (path, data, { create = true }) => {
            const fileHandle = await getFileHandle(path, { create })
            const writableStream = await fileHandle.createWritable()
            await writableStream.write(data)
            await writableStream.close()
            return toEntry(path, fileHandle)
        },

        ensureDir: async path => {
            await getDirectory(path, { create: true })
        },

        remove: async (path, { recursive = false }) => {
            if (!path)
                throw storageError(StorageErrors.NotSupported, "Can't remove the root folder")

            const directory = await getDirectory(parentPath(path))
            await directory.removeEntry(baseName(path), { recursive })
        },
    })
}
