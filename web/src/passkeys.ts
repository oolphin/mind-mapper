// Clés d'accès (WebAuthn) : passage entre les options JSON de l'API (base64url) et l'API du
// navigateur (ArrayBuffer). Les navigateurs récents savent le faire seuls
// (parseCreationOptionsFromJSON, toJSON) ; sinon la conversion est faite ici.
import { api, withReauth } from "./api";

type Json = Record<string, unknown>;

const b64ToBuf = (s: string): ArrayBuffer => {
  const pad = "=".repeat((4 - (s.length % 4)) % 4);
  const bin = atob(s.replace(/-/g, "+").replace(/_/g, "/") + pad);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out.buffer;
};

const bufToB64 = (b: ArrayBuffer | null | undefined): string => {
  if (!b) return "";
  const bytes = new Uint8Array(b);
  let bin = "";
  for (const x of bytes) bin += String.fromCharCode(x);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
};

/** Le navigateur sait-il utiliser des clés d'accès ? */
export const passkeysSupported = () => typeof window !== "undefined" && !!window.PublicKeyCredential && !!navigator.credentials;

type PKC = typeof PublicKeyCredential & {
  parseCreationOptionsFromJSON?: (o: Json) => PublicKeyCredentialCreationOptions;
  parseRequestOptionsFromJSON?: (o: Json) => PublicKeyCredentialRequestOptions;
};

function creation(o: Json): PublicKeyCredentialCreationOptions {
  const P = window.PublicKeyCredential as PKC;
  if (P.parseCreationOptionsFromJSON) return P.parseCreationOptionsFromJSON(o);
  const user = o.user as Json;
  return {
    ...(o as unknown as PublicKeyCredentialCreationOptions),
    challenge: b64ToBuf(o.challenge as string),
    user: { ...(user as unknown as PublicKeyCredentialUserEntity), id: b64ToBuf(user.id as string) },
    excludeCredentials: ((o.excludeCredentials as Json[]) ?? []).map((c) => ({ ...(c as unknown as PublicKeyCredentialDescriptor), id: b64ToBuf(c.id as string) })),
  };
}

function request(o: Json): PublicKeyCredentialRequestOptions {
  const P = window.PublicKeyCredential as PKC;
  if (P.parseRequestOptionsFromJSON) return P.parseRequestOptionsFromJSON(o);
  return {
    ...(o as unknown as PublicKeyCredentialRequestOptions),
    challenge: b64ToBuf(o.challenge as string),
    allowCredentials: ((o.allowCredentials as Json[]) ?? []).map((c) => ({ ...(c as unknown as PublicKeyCredentialDescriptor), id: b64ToBuf(c.id as string) })),
  };
}

function serialize(cred: PublicKeyCredential): Json {
  const withJson = cred as unknown as { toJSON?: () => Json };
  if (typeof withJson.toJSON === "function") return withJson.toJSON();
  const r = cred.response as AuthenticatorAttestationResponse & AuthenticatorAssertionResponse;
  const response: Json = { clientDataJSON: bufToB64(r.clientDataJSON) };
  if ("attestationObject" in r && r.attestationObject) {
    response.attestationObject = bufToB64(r.attestationObject);
    response.transports = typeof r.getTransports === "function" ? r.getTransports() : [];
  } else {
    response.authenticatorData = bufToB64(r.authenticatorData);
    response.signature = bufToB64(r.signature);
    response.userHandle = bufToB64(r.userHandle);
  }
  return { id: cred.id, rawId: bufToB64(cred.rawId), type: cred.type, response, clientExtensionResults: {} };
}

/** Enregistre une nouvelle clé d'accès pour le compte connecté. */
export async function addPasskey(name: string) {
  const begin = await withReauth(() => api.passkeyRegisterBegin());
  const cred = (await navigator.credentials.create({ publicKey: creation(begin.options) })) as PublicKeyCredential | null;
  if (!cred) throw new Error("annulé");
  return api.passkeyRegisterFinish(begin.flow, serialize(cred), name);
}

/** Connexion par clé d'accès, sans identifiant (le navigateur propose les clés de ce site). */
export async function signInWithPasskey() {
  const begin = await api.passkeyLoginBegin();
  const cred = (await navigator.credentials.get({ publicKey: request(begin.options) })) as PublicKeyCredential | null;
  if (!cred) throw new Error("annulé");
  return api.passkeyLoginFinish(begin.flow, serialize(cred));
}

/** Ressaisie par clé d'accès (mode administrateur renforcé). */
export async function reauthWithPasskey() {
  const begin = await api.passkeyReauthBegin();
  const cred = (await navigator.credentials.get({ publicKey: request(begin.options) })) as PublicKeyCredential | null;
  if (!cred) throw new Error("annulé");
  await api.passkeyReauthFinish(begin.flow, serialize(cred));
}
