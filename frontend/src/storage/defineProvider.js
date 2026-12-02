import { storageError, StorageErrors, isNotFoundError } from "./errors"
import { normalizePath } from "./paths"

/*
    A storage provider is a plain object that lets SynBioSuite use some folder (on the local drive,
    in Google Drive, in OneDrive, etc.) as its working directory. Every file operation takes a
    root-relative path (see paths.js) so the rest of the app never touches provider-specific handles
    or ids.

    Required Attributes:
        id                      unique string, e.g. "local"
        label                   name shown to the user, e.g. "Local Drive"
        remote                  boolean: true if every call goes over the network (Google Drive,
                                OneDrive...), false for local access. The GUI uses it to decide on
                                loading states, write batching, loading overlays, etc.
        supportedBrowsers       non-empty array of Browsers values this provider works in, shown to
                                the user (e.g. "only available in Chrome and Edge"). Use
                                CHROMIUM_BROWSERS for File System Access API providers and
                                ALL_BROWSERS for ones that only need network access (Google Drive...)
        isSupported()           can this provider run in the current browser? This is the runtime
                                feature check; supportedBrowsers is only for display
        pickRoot()              let the user choose a root folder. Resolves to a mount target, or
                                null if they cancelled
        mount(target)           make `target` the root folder that every other call works inside.
                                `target` comes from pickRoot(), or is a value saved earlier from
                                serializeMount(). Resolves to { name }
        unmount()
        isMounted()
        getRootName()
        list({ depth })         resolves to FileEntry[] for everything under the root, descending
                                `depth` subdirectory levels (default 1)
        stat(path)              resolves to a FileEntry, or throws NotFoundError
        read(path)              resolves to a Blob (or File)
        write(path, data, { create })       writes a string / Blob / ArrayBuffer, creating the file
                                            and any missing parent folders unless create is false.
                                            Resolves to a FileEntry
        ensureDir(path)         create a folder (and parents) if missing
        remove(path, { recursive })

    Optional:
        icon                    react component for the landing page
        rename(from, to)        falls back to read + write + remove
        serializeMount()        something that can be saved (e.g. in IndexedDB) and later passed to
                                mount() to restore the session after a reload. Return null if the
                                session can't be restored. Defaults to () => null

    A FileEntry looks like:

        {
            path: "assays/foo.xdc",
            name: "foo.xdc",
            kind: "file" | "directory",
            size: 1234,                  // files only
            lastModified: 1700000000000, // ms since epoch, when known
            mimeType: "application/json" // when known
        }
*/

export const Browsers = {
    Chrome: "Chrome",
    Edge: "Edge",
    Opera: "Opera",
    Firefox: "Firefox",
    Safari: "Safari",
}

export const ALL_BROWSERS = Object.freeze(Object.values(Browsers))
export const CHROMIUM_BROWSERS = Object.freeze([Browsers.Chrome, Browsers.Edge, Browsers.Opera])

const REQUIRED_KEYS = [
    "id", "label", "remote", "supportedBrowsers", "isSupported",
    "pickRoot", "mount", "unmount", "isMounted", "getRootName",
    "list", "stat", "read", "write", "ensureDir", "remove",
]


export function defineProvider(definition) {

    const missing = REQUIRED_KEYS.filter(key => definition[key] == null)
    if (missing.length)
        throw new Error(`Storage provider "${definition.id}" is missing: ${missing.join(", ")}`)

    if (typeof definition.remote !== "boolean")
        throw new Error(`Storage provider "${definition.id}" must set remote to true or false`)

    const { supportedBrowsers } = definition
    if (!Array.isArray(supportedBrowsers) || !supportedBrowsers.length)
        throw new Error(`Storage provider "${definition.id}" must list at least one supported browser`)

    const unknown = supportedBrowsers.filter(browser => !ALL_BROWSERS.includes(browser))
    if (unknown.length)
        throw new Error(`Storage provider "${definition.id}" lists unknown browsers: ${unknown.join(", ")}`)

    const provider = {
        serializeMount: () => null,
        ...definition,

        // normalize paths once here so providers can trust what they receive.
        // async so a bad path comes back as a rejected promise, not a throw
        stat: async path => definition.stat(normalizePath(path)),
        read: async path => definition.read(normalizePath(path)),
        write: async (path, data, options = {}) => definition.write(normalizePath(path), data, options),
        ensureDir: async path => definition.ensureDir(normalizePath(path)),
        remove: async (path, options = {}) => definition.remove(normalizePath(path), options),
        list: async (options = {}) => definition.list({ depth: 1, ...options }),
    }

    provider.exists = async path => {
        try {
            await provider.stat(path)
            return true
        }
        catch (error) {
            if (isNotFoundError(error)) return false
            throw error
        }
    }

    provider.rename = definition.rename ?
        async (from, to) => definition.rename(normalizePath(from), normalizePath(to)) :
        async (from, to) => copyThenRemove(provider, normalizePath(from), normalizePath(to))

    return provider
}


// Fallback rename for providers without a native one
async function copyThenRemove(provider, from, to) {
    if (from === to)
        return provider.stat(from)

    const source = await provider.stat(from)
    if (source.kind !== "file")
        throw storageError(StorageErrors.NotSupported, `"${provider.id}" can't rename folders`)

    if (await provider.exists(to))
        throw storageError(StorageErrors.AlreadyExists, `Can't rename to "${to}": it already exists`)

    const content = await provider.read(from)
    const entry = await provider.write(to, content)
    await provider.remove(from)
    return entry
}
