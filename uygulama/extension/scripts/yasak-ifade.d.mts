export interface YasakIfadeIhlali {
  dosya: string;
  satir: number;
  ifade: string;
}

export function satirdaYasakIfadeBul(satir: string): string | null;
export function yasakIfadeTara(kokDizin: string): YasakIfadeIhlali[];
export function cliCalistir(
  kokDizin: string,
  yazdir?: (satir: string) => void,
): number;
export function metindeYasakIfadeBul(icerik: string): Array<{ satir: number; ifade: string }>;
