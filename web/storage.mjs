const DATABASE_NAME = "meletiq-inkform-web";
const DATABASE_VERSION = 1;
const STORE_NAME = "projects";

function requestResult(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error("IndexedDB request failed"));
  });
}

export function openProjectDatabase(indexedDBApi = globalThis.indexedDB) {
  if (!indexedDBApi) return Promise.reject(new Error("This browser does not provide IndexedDB"));
  return new Promise((resolve, reject) => {
    const request = indexedDBApi.open(DATABASE_NAME, DATABASE_VERSION);
    request.onupgradeneeded = () => {
      const database = request.result;
      if (!database.objectStoreNames.contains(STORE_NAME)) {
        database.createObjectStore(STORE_NAME, { keyPath: "project_id" });
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error("Could not open local project storage"));
    request.onblocked = () => reject(new Error("Close older Inkform tabs to update local storage"));
  });
}

export async function putProject(project, databasePromise = openProjectDatabase()) {
  const database = await databasePromise;
  return new Promise((resolve, reject) => {
    const transaction = database.transaction(STORE_NAME, "readwrite");
    transaction.oncomplete = () => resolve(project.project_id);
    transaction.onerror = () => reject(transaction.error ?? new Error("Project save failed"));
    transaction.onabort = () => reject(transaction.error ?? new Error("Project save was interrupted"));
    transaction.objectStore(STORE_NAME).put(project);
  });
}

export async function getProject(projectId, databasePromise = openProjectDatabase()) {
  const database = await databasePromise;
  return requestResult(database.transaction(STORE_NAME, "readonly").objectStore(STORE_NAME).get(projectId));
}

export async function listProjects(databasePromise = openProjectDatabase()) {
  const database = await databasePromise;
  const rows = await requestResult(database.transaction(STORE_NAME, "readonly").objectStore(STORE_NAME).getAll());
  return rows.sort((left, right) => left.metadata.family.localeCompare(right.metadata.family));
}

export async function deleteProject(projectId, databasePromise = openProjectDatabase()) {
  const database = await databasePromise;
  return new Promise((resolve, reject) => {
    const transaction = database.transaction(STORE_NAME, "readwrite");
    transaction.oncomplete = () => resolve();
    transaction.onerror = () => reject(transaction.error ?? new Error("Project deletion failed"));
    transaction.onabort = () => reject(transaction.error ?? new Error("Project deletion was interrupted"));
    transaction.objectStore(STORE_NAME).delete(projectId);
  });
}
