/** The address when it is a web link, else undefined: a javascript: address must never become a href. */
export const webUrl = (url: string | null | undefined): string | undefined => (url && /^https?:\/\//i.test(url) ? url : undefined);
