/**
 * URL de base de l'API, préfixe `/api/v1` compris. Module sans dépendance :
 * le portail public de dépôt (`api-depot-public`) et l'authentification la
 * lisent sans charger le client authentifié (`api-core`).
 */
export const API_BASE_URL: string =
  import.meta.env.VITE_API_URL ?? "http://localhost:8021/api/v1";
