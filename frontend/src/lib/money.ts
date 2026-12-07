export const money = (value: number | null) => (value === null ? "–" : `${Math.round(value).toLocaleString("en-US")} đ`);
