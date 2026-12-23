export const milhar = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 });

/** "2.800,50", "2800.5" e "2800" viram número; o que não der vira zero. */
export function ler(digitado) {
  let texto = digitado.replace(/[^\d.,]/g, "");
  if (texto.includes(",")) texto = texto.replace(/\./g, "").replace(",", ".");
  else if (/^\d{1,3}(\.\d{3})+$/.test(texto)) texto = texto.replace(/\./g, "");
  return Math.min(Number.parseFloat(texto) || 0, 9_999_999);
}
