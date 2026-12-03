import { getProvider, getActiveProviderId, setActiveProvider } from "./registry"

/*
    Mounting helpers: make a provider the working directory, and undo that again.

    Picking a folder and deciding whether to keep it are separate steps (e.g. a folder without a
    study.json only becomes the working directory once the user finishes creating a study), so
    callers can capture the current mount first and restore it if they back out.
*/


// mount `target` on the provider and make it the active one. Resolves to { providerId, name }
export async function mountStorage(providerId, target) {
    const provider = getProvider(providerId)
    if (!provider)
        throw new Error(`Unknown storage provider: ${providerId}`)

    const { name } = await provider.mount(target)
    setActiveProvider(providerId)
    return { providerId, name }
}


// remember what is mounted right now so it can be restored with restoreMount()
export function captureMount() {
    const providerId = getActiveProviderId()
    const provider = providerId != null ? getProvider(providerId) : null

    return {
        providerId,
        target: provider?.isMounted() ? provider.serializeMount() : null,
    }
}


// go back to a mount captured earlier. `probedProviderId` is the provider that was mounted in the
// meantime, so it can be unmounted if it isn't the one being restored
export async function restoreMount(snapshot, probedProviderId = null) {
    if (probedProviderId != null && probedProviderId !== snapshot?.providerId)
        getProvider(probedProviderId)?.unmount()

    if (snapshot?.providerId != null && snapshot.target != null) {
        await mountStorage(snapshot.providerId, snapshot.target)
        return
    }

    // nothing restorable was mounted before
    if (snapshot?.providerId != null)
        getProvider(snapshot.providerId)?.unmount()
    setActiveProvider(null)
}
