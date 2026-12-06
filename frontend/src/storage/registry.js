import { storageError, StorageErrors } from "./errors"

/*
    Keeps track of every available storage provider and which one is currently being used as the working directory.

    The active provider lives here rather than in redux because providers hold non-serializable things (directory
    handles, auth clients). Redux only needs to know the active provider's id.
*/

const providers = new Map()
let activeProviderId = null


export function registerProvider(provider) {
    if (providers.has(provider.id))
        console.warn(`Storage provider "${provider.id}" was registered twice. Replacing it.`)

    providers.set(provider.id, provider)
    return provider
}

export function unregisterProvider(id) {
    providers.delete(id)
    if (activeProviderId === id)
        activeProviderId = null
}

export function getProvider(id) {
    return providers.get(id)
}

export function getProviders() {
    return [...providers.values()]
}

export function getSupportedProviders() {
    return getProviders().filter(provider => provider.isSupported())
}


// Active provider

export function setActiveProvider(id) {
    if (id != null && !providers.has(id))
        throw new Error(`Unknown storage provider: ${id}`)

    activeProviderId = id
}

export function getActiveProviderId() {
    return activeProviderId
}

// The provider the app should read and write through right now
export function getActiveStorage() {
    const provider = providers.get(activeProviderId)
    if (!provider)
        throw storageError(StorageErrors.NotMounted, "No storage provider is active")

    return provider
}
