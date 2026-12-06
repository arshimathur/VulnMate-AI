import assert from 'node:assert/strict'
import test from 'node:test'
import {
  addWorkspaceHeader,
  persistWorkspaceSelection,
  restoreWorkspaceSelection,
  workspaceSelectionKey,
} from '../src/services/workspaceSelection.ts'

function createStorage() {
  const values = new Map()
  return {
    getItem(key) { return values.get(key) ?? null },
    setItem(key, value) { values.set(key, value) },
    removeItem(key) { values.delete(key) },
  }
}

test('selected workspace survives authentication refresh after memberships load', () => {
  const storage = createStorage()
  const userId = 'user-a'
  const workspaces = ['workspace-a', 'workspace-b']
  persistWorkspaceSelection(userId, workspaces[1], storage)

  // A new app/API-client initialization restores only after the returned
  // authenticated membership IDs are available.
  assert.equal(restoreWorkspaceSelection(userId, workspaces, storage), 'workspace-b')
})

test('workspace choices are isolated by authenticated user ID', () => {
  const storage = createStorage()
  persistWorkspaceSelection('user-a', 'workspace-a-private', storage)
  persistWorkspaceSelection('user-b', 'workspace-b-private', storage)

  assert.equal(restoreWorkspaceSelection('user-a', ['workspace-a-private'], storage), 'workspace-a-private')
  assert.equal(restoreWorkspaceSelection('user-b', ['workspace-b-private'], storage), 'workspace-b-private')
  assert.equal(storage.getItem(workspaceSelectionKey('user-a')), 'workspace-a-private')
})

test('switching workspace persists the new selection for the next refresh', () => {
  const storage = createStorage()
  const ids = ['workspace-a', 'workspace-b']
  persistWorkspaceSelection('user-a', ids[0], storage)
  persistWorkspaceSelection('user-a', ids[1], storage)

  assert.equal(restoreWorkspaceSelection('user-a', ids, storage), ids[1])
})

test('inaccessible stored workspace falls back to a current membership and persists it', () => {
  const storage = createStorage()
  persistWorkspaceSelection('user-a', 'removed-workspace', storage)

  assert.equal(restoreWorkspaceSelection('user-a', ['remaining-workspace'], storage), 'remaining-workspace')
  assert.equal(storage.getItem(workspaceSelectionKey('user-a')), 'remaining-workspace')
})

test('user with no memberships has no active selection and stale key is removed', () => {
  const storage = createStorage()
  persistWorkspaceSelection('user-a', 'removed-workspace', storage)

  assert.equal(restoreWorkspaceSelection('user-a', [], storage), null)
  assert.equal(storage.getItem(workspaceSelectionKey('user-a')), null)
})

test('API request headers carry the restored workspace ID', () => {
  const storage = createStorage()
  persistWorkspaceSelection('user-a', 'workspace-b', storage)
  const activeId = restoreWorkspaceSelection('user-a', ['workspace-a', 'workspace-b'], storage)
  const headers = new Headers()
  addWorkspaceHeader(headers, activeId)

  assert.equal(headers.get('X-Workspace-ID'), 'workspace-b')
})

test('without an existing choice, multiple workspaces still require explicit selection', () => {
  assert.equal(restoreWorkspaceSelection('new-user', ['workspace-a', 'workspace-b'], createStorage()), null)
})
