export const WORKSPACE_SELECTION_PREFIX = 'vulnmate.active-workspace.'

export type WorkspaceSelectionStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>

export function workspaceSelectionKey(userId: string): string {
  return `${WORKSPACE_SELECTION_PREFIX}${userId}`
}

/**
 * Restore a workspace only when it is present in the current authenticated
 * membership list. If a previously selected workspace became inaccessible,
 * move to the first currently authorized workspace. With no saved choice,
 * preserve the existing explicit selection behavior for multi-workspace users.
 */
export function restoreWorkspaceSelection(
  userId: string,
  workspaceIds: string[],
  storage: WorkspaceSelectionStorage,
): string | null {
  const key = workspaceSelectionKey(userId)
  let savedId: string | null = null
  try {
    savedId = storage.getItem(key)
  } catch {
    // Storage can be unavailable in restricted browser contexts.
  }

  if (workspaceIds.length === 0) {
    try { storage.removeItem(key) } catch { /* selection remains memory-only */ }
    return null
  }

  if (savedId && workspaceIds.includes(savedId)) return savedId

  if (savedId) {
    const fallbackId = workspaceIds[0]
    persistWorkspaceSelection(userId, fallbackId, storage)
    return fallbackId
  }

  if (workspaceIds.length === 1) {
    persistWorkspaceSelection(userId, workspaceIds[0], storage)
    return workspaceIds[0]
  }

  return null
}

export function persistWorkspaceSelection(
  userId: string,
  workspaceId: string,
  storage: WorkspaceSelectionStorage,
): void {
  try { storage.setItem(workspaceSelectionKey(userId), workspaceId) } catch {
    // Keep the active in-memory selection even when browser storage is blocked.
  }
}

export function addWorkspaceHeader(
  headers: { set(name: string, value: string): void },
  workspaceId: string | null,
): void {
  if (workspaceId) headers.set('X-Workspace-ID', workspaceId)
}
