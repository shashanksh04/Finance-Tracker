import { pushApi } from './api';

/** Why notifications can't be switched on here, or null when they can. */
export type PushBlocker = 'install' | 'unsupported' | 'denied' | null;

const isIos = () =>
  /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

export function isInstalled(): boolean {
  return window.matchMedia('(display-mode: standalone)').matches || (navigator as any).standalone === true;
}

export function pushBlocker(): PushBlocker {
  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    // Apple only offers notifications to apps opened from the Home Screen.
    return isIos() && !isInstalled() ? 'install' : 'unsupported';
  }
  return Notification.permission === 'denied' ? 'denied' : null;
}

const toBytes = (key: string) =>
  Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));

/** The device can leave these requests unanswered, so never wait on one for good. */
function answer<T>(request: Promise<T>, seconds: number): Promise<T> {
  return Promise.race([
    request,
    new Promise<never>((_, reject) => setTimeout(
      () => reject(new Error("This device's notification service isn't responding. Try again later.")), seconds * 1000)),
  ]);
}

// The address this device was registered under, so signing out can always remove it.
const ENDPOINT_KEY = 'push-endpoint';

async function currentSubscription(): Promise<PushSubscription | null> {
  if (!('serviceWorker' in navigator) || !('PushManager' in window)) return null;
  const registration = await navigator.serviceWorker.getRegistration();
  return registration ? answer(registration.pushManager.getSubscription(), 5) : null;
}

export async function isPushOn(): Promise<boolean> {
  return !!(await currentSubscription()) && Notification.permission === 'granted';
}

async function subscribe(): Promise<void> {
  const { data } = await pushApi.getKey();
  const key = toBytes(data.key);
  let subscription = await currentSubscription();
  const usedKey = subscription?.options.applicationServerKey;
  if (subscription && usedKey && String(new Uint8Array(usedKey)) !== String(key)) {
    await answer(subscription.unsubscribe(), 5); // made for an old server key, so it no longer works
    subscription = null;
  }
  if (!subscription) {
    const registration = await answer(navigator.serviceWorker.ready, 10);
    subscription = await answer(registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }), 20);
  }
  const { endpoint, keys } = subscription.toJSON();
  localStorage.setItem(ENDPOINT_KEY, endpoint!);
  await pushApi.subscribe({ endpoint: endpoint!, p256dh: keys!.p256dh, auth: keys!.auth });
}

/** Must be called straight from a tap: iOS ignores permission requests otherwise. */
export async function enablePush(): Promise<boolean> {
  if ((await Notification.requestPermission()) !== 'granted') return false;
  await subscribe();
  return true;
}

export async function disablePush(): Promise<void> {
  const endpoint = localStorage.getItem(ENDPOINT_KEY);
  try {
    // The server first: once it forgets this device, nothing more is sent to it.
    if (endpoint) {
      await pushApi.unsubscribe(endpoint);
      localStorage.removeItem(ENDPOINT_KEY);
    }
  } finally {
    const subscription = await currentSubscription();
    if (subscription) await answer(subscription.unsubscribe(), 5);
  }
}

/** On opening the app: keep a device that has notifications on registered with the server. */
export async function refreshPush(): Promise<void> {
  try {
    if (await isPushOn()) await subscribe();
  } catch { /* tried again next time the app opens */ }
}
