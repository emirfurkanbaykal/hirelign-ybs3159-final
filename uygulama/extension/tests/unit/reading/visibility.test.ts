import { afterEach, describe, expect, it } from 'vitest';
import { isElementHidden } from '../../../src/lib/reading/visibility';

describe('visibility', () => {
  afterEach(() => {
    document.head.innerHTML = '';
    document.body.innerHTML = '';
  });

  it('hidden, aria-hidden ve özel etiketleri görünmez sayar', () => {
    const doc = new DOMParser().parseFromString(
      `<!DOCTYPE html><html><body>
        <div id="vis">Görünür</div>
        <div id="hid" hidden>Gizli</div>
        <div id="aria-lo" aria-hidden="true">Gizli</div>
        <div id="aria-up" ARIA-HIDDEN="TRUE">Gizli</div>
        <div id="aria-false" aria-hidden="false">Görünür</div>
        <template id="tpl">Gizli</template>
        <script id="scr">const x = 1;</script>
        <style id="sty">.a{}</style>
        <noscript id="nos">Gizli</noscript>
      </body></html>`,
      'text/html',
    );

    expect(isElementHidden(doc.getElementById('vis')!)).toBe(false);
    expect(isElementHidden(doc.getElementById('aria-false')!)).toBe(false);

    expect(isElementHidden(doc.getElementById('hid')!)).toBe(true);
    expect(isElementHidden(doc.getElementById('aria-lo')!)).toBe(true);
    expect(isElementHidden(doc.getElementById('aria-up')!)).toBe(true);
    expect(isElementHidden(doc.getElementById('tpl')!)).toBe(true);
    expect(isElementHidden(doc.getElementById('scr')!)).toBe(true);
    expect(isElementHidden(doc.getElementById('sty')!)).toBe(true);
    expect(isElementHidden(doc.getElementById('nos')!)).toBe(true);
  });

  it('hesaplanmış stil kurallarıyla gizlenen öğeleri ve atalarını yakalar', () => {
    const styleEl = document.createElement('style');
    styleEl.textContent = '.css-gizli { display: none; }';
    document.head.appendChild(styleEl);

    document.body.innerHTML = `
      <div id="css-hidden" class="css-gizli"><span id="css-child">Gizli</span></div>
      <div id="disp" style="display: none">Gizli</div>
      <div id="vis-hid" style="visibility: hidden">Gizli</div>
      <div id="vis-col" style="visibility: collapse">Gizli</div>
      <div id="opac" style="opacity: 0">Gizli</div>
      <div id="opac-half" style="opacity: 0.5">Görünür</div>
      <div id="fsize" style="font-size: 0">Gizli</div>
      <div id="fsize-px" style="font-size: 0px">Gizli</div>
      <div id="fsize-ok" style="font-size: 14px">Görünür</div>
    `;

    expect(isElementHidden(document.getElementById('css-hidden')!)).toBe(true);
    expect(isElementHidden(document.getElementById('css-child')!)).toBe(true);
    expect(isElementHidden(document.getElementById('disp')!)).toBe(true);
    expect(isElementHidden(document.getElementById('vis-hid')!)).toBe(true);
    expect(isElementHidden(document.getElementById('vis-col')!)).toBe(true);
    expect(isElementHidden(document.getElementById('opac')!)).toBe(true);
    expect(isElementHidden(document.getElementById('fsize')!)).toBe(true);
    expect(isElementHidden(document.getElementById('fsize-px')!)).toBe(true);

    expect(isElementHidden(document.getElementById('opac-half')!)).toBe(false);
    expect(isElementHidden(document.getElementById('fsize-ok')!)).toBe(false);
  });
});
