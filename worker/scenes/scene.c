// scene.c — библиотека сцен: по заданию (job.txt) рисует готовую вставку. ./scene кадр0 кадр1 [шаг] > rgb24
#include "core.h"

// ---------- задание: числа, буквы, картинки, облака точек ----------
typedef struct { char n[24]; int k; float v[96]; } Par; static Par PR[160]; static int npr;
typedef struct { char n[24]; int id; } Nam; static Nam SM[400]; static int nsm;
typedef struct { char n[24]; int w, h, nm, mw[9], mh[9]; uint8_t *mp[9]; } Img; static Img IM[24]; static int nim;
typedef struct { char n[24]; Cloud c; } NC; static NC XC[8]; static int nxc;
static int GL[128]; static float GA[128];                                                      // цифры и знаки: маска и ширина
static const Par *PF(const char *n) { for (int i = 0; i < npr; i++) if (!strcmp(PR[i].n, n)) return PR + i; return 0; }
static float F(const char *n, int i, float d) { const Par *p = PF(n); return p && i < p->k ? p->v[i] : d; }
static int Fn(const char *n) { const Par *p = PF(n); return p ? p->k : 0; }
static int S(const char *n) { for (int i = 0; i < nsm; i++) if (!strcmp(SM[i].n, n)) return SM[i].id; return -1; }
static int Si(const char *n, int i) { char b[32]; snprintf(b, 32, "%s%d", n, i); return S(b); }
static Img *I_(const char *n) { for (int i = 0; i < nim; i++) if (!strcmp(IM[i].n, n)) return IM + i; return 0; }
static Cloud *CLD(const char *n) { for (int i = 0; i < nxc; i++) if (!strcmp(XC[i].n, n)) return &XC[i].c; return 0; }
static float LINL[256];
static C3 ACC = {1, .10f, .07f}, ACH = {1, .56f, .42f};                                        // главный цвет сцены и его раскалённый край
static const C3 GR = {.60f, .61f, .60f}, DIM = {.40f, .42f, .44f};
static float DUR, X0, YT;

// ---------- картинка на плоскости в 3D (слой с прозрачностью и смазом) ----------
static float pl[H * W * 4]; static int py0 = H, py1 = 0;
static inline void timg(const Img *m, float u, float v, float lv, float *o) {
    lv = lv < 0 ? 0 : lv > m->nm - 1 ? m->nm - 1 : lv; int l0 = (int)lv; float fl = lv - l0; float r[2][4];
    for (int q = 0; q < 2; q++) { int l = l0 + q < m->nm ? l0 + q : l0, w = m->mw[l], h = m->mh[l]; float x = u * w - .5f, y = v * h - .5f; int i = (int)floorf(x), j = (int)floorf(y); float fx = x - i, fy = y - j; int i1 = i + 1, j1 = j + 1; i = i < 0 ? 0 : i >= w ? w - 1 : i; i1 = i1 < 0 ? 0 : i1 >= w ? w - 1 : i1; j = j < 0 ? 0 : j >= h ? h - 1 : j; j1 = j1 < 0 ? 0 : j1 >= h ? h - 1 : j1; const uint8_t *p = m->mp[l];
        for (int c = 0; c < 4; c++) { float a = p[(j * w + i) * 4 + c], b = p[(j * w + i1) * 4 + c], d = p[(j1 * w + i) * 4 + c], e = p[(j1 * w + i1) * 4 + c]; r[q][c] = (a * (1 - fx) + b * fx) * (1 - fy) + (d * (1 - fx) + e * fx) * fy; } if (fl < .02f) { memcpy(r[1], r[0], 16); break; } }
    for (int c = 0; c < 4; c++) o[c] = mx(r[0][c], r[1][c], fl);
}
static void plane(const Cam *k, const Img *m, V3 o, V3 ux, V3 uy, float L, float a, float w, float blur) {   // o — левый верх, ux и uy — стороны
    if (!m || a <= 0 || dot(ux, ux) < 1e-8f || dot(uy, uy) < 1e-8f) return;      /* сторона нулевой длины (маркер только начал строку) — рисовать нечего, а деление на ноль роняло сцену */
    float x, y, z, bx0 = 1e9f, bx1 = -1e9f, by0 = 1e9f, by1 = -1e9f; for (int i = 0; i < 4; i++) { if (!prj(k, add(o, add(mul(ux, i & 1), mul(uy, i >> 1))), &x, &y, &z)) { x = i & 1 ? W : 0; y = i >> 1 ? H : 0; } bx0 = fminf(bx0, x); bx1 = fmaxf(bx1, x); by0 = fminf(by0, y); by1 = fmaxf(by1, y); } if (DRY) { tr(-100 - (int)(m - IM), a * L, bx0, by0, bx1, by1); return; }
    int x0 = (int)fmaxf(0, bx0 - 2), x1 = (int)fminf(W - 1, bx1 + 2), y0 = (int)fmaxf(0, by0 - 2), y1 = (int)fminf(H - 1, by1 + 2); if (y1 < y0 || x1 < x0) return; if (y0 < py0) py0 = y0; if (y1 >= py1) py1 = y1 + 1;
    V3 n = nrm(cross(ux, uy)), oc = sub(o, k->c); float no = dot(n, oc), l1 = dot(ux, ux), l2 = dot(uy, uy), tx = m->w / sqrtf(l1);
    for (int j = y0; j <= y1; j++) for (int i = x0; i <= x1; i++) { V3 d = add(add(mul(k->f, k->F), mul(k->r, i + .5f - k->cx)), mul(k->u, k->cy - j - .5f)); float dn = dot(n, d); if (fabsf(dn) < 1e-6f) continue; float t = no / dn; if (t <= 0) continue; V3 p = sub(mul(d, t), oc); float u = dot(p, ux) / l1, v = dot(p, uy) / l2, zz = t * k->F, pw = zz / k->F, eu = pw / sqrtf(l1), ev = pw / sqrtf(l2); float cv = cl((u + eu) / (2 * eu)) * cl((1 - u + eu) / (2 * eu)) * cl((v + ev) / (2 * ev)) * cl((1 - v + ev) / (2 * ev)); if (cv <= 0) continue;
        float co = cocf(k, zz) + blur, q[4]; timg(m, u, v, log2f(fmaxf(1, tx * pw * (1 + co * 1.1f))), q); float A = q[3] / 255 * a * cv * w, *g = pl + (j * W + i) * 4; g[0] += LINL[(int)q[0]] * L * A; g[1] += LINL[(int)q[1]] * L * A; g[2] += LINL[(int)q[2]] * L * A; g[3] += A; }
}
static void flushp(void) { if (DRY) return; for (int i = py0 * W; i < py1 * W; i++) { float *q = pl + i * 4; if (q[3] <= 0) continue; float *p = acc + i * 3, k = 1 - fminf(1, q[3]); p[0] = p[0] * k + q[0]; p[1] = p[1] * k + q[1]; p[2] = p[2] * k + q[2]; } if (py1 > py0) memset(pl + py0 * W * 4, 0, (size_t)(py1 - py0) * W * 16); py0 = H; py1 = 0; }
static void spr(int id, float x, float y, float s, float an, C3 c, float L, float blur) {       // значок-силуэт, светится; an — поворот
    if (id < 0 || L <= 0) return; const Mask *m = &MK[id]; if (DRY) { float h = fmaxf(m->w, m->h) * .5f * s; tr(id, L, x - h, y - h, x + h, y + h); return; } float q0 = s / (1 + blur * .5f); int l = 0; while (q0 < .62f && l < m->nm - 1) q0 *= 2, l++; float R = hypotf(m->w, m->h) * .5f * s + 2, ca = cosf(an), sa = sinf(an); int x0 = (int)fmaxf(0, x - R), x1 = (int)fminf(W - 1, x + R), y0 = (int)fmaxf(0, y - R), y1 = (int)fminf(H - 1, y + R);
    for (int j = y0; j <= y1; j++) for (int i = x0; i <= x1; i++) { float dx = (i + .5f - x) / s, dy = (j + .5f - y) / s, a = smp(m, l, dx * ca + dy * sa + m->w * .5f, -dx * sa + dy * ca + m->h * .5f); if (a <= 0) continue; a *= L; float *p = acc + (j * W + i) * 3; p[0] += a * c.r; p[1] += a * c.g; p[2] += a * c.b; }
}

// ---------- надписи ----------
static float txw(const char *s, float sc) { float x = 0; for (; *s; s++) x += GA[(int)*s] * sc; return x; }
static float txt(const char *s, float x, float y, float sc, C3 c, float a) { for (; *s; s++) { if (GL[(int)*s] >= 0) put(GL[(int)*s], x, y, sc, c, a, ALL); x += GA[(int)*s] * sc; } return x; }
static void fmtn(char *b, double v, int dec) { char t[40]; snprintf(t, 40, "%.*f", dec, v); int neg = t[0] == '-', n = 0; char *p = t + neg; int L = 0; while (p[L] && p[L] != '.') L++; if (neg) b[n++] = 'm'; for (int i = 0; p[i]; i++) { if (i < L && i && (L - i) % 3 == 0 && L > 3) b[n++] = ' '; b[n++] = p[i] == '.' ? ',' : p[i]; } b[n] = 0; }
static void dark(float y0, float y1, float a) { if (DRY) return; for (int j = 0; j < H; j++) { float k = 1 - a * ss(y0, y1, j); if (k > .999f) continue; float *p = dsp + j * W * 3; for (int i = 0; i < W * 3; i++) p[i] *= k; } }
static void rowin(int id, float x, float y, float s, C3 c, float t, float t0, float a) {        // строка выезжает из-под своей линии
    if (id < 0) return; const Mask *m = &MK[id]; float h0 = (m->h + 16) * s; for (int q = 0; q < 3; q++) { float e = eo(lin(t0, t0 + .42f, t + q * SHUT / 3), 4.2f); if (e <= 0) continue; put(id, x, y + (1 - e) * h0, s, c, a / 3, y - m->base * s - 5, y + (m->h - m->base) * s + 5); }
}
static float hdr(float t, float t0) {                                                           // рубрика и заголовок сцены: слева сверху
    float y = YT; int k = S("kick"), n = 0; while (Si("t", n) >= 0) n++; float a = 1;
    if (k >= 0) { float e = eo(lin(t0, t0 + .35f, t), 4); for (int j = 0; j < 34; j++) for (int i = 0; i < 9 * e; i++) { float *q = lay + (((int)y - 31 + j) * W + (int)X0 + i) * 4; q[0] = RED.r; q[1] = RED.g; q[2] = RED.b; q[3] = 1; } if ((int)y - 31 < ly0) ly0 = (int)y - 31; if ((int)y + 4 > ly1) ly1 = (int)y + 4; put(k, X0 + 26 + (1 - e) * 24, y, 1, (C3){.74f, .75f, .74f}, e, ALL); y += 26; }
    for (int i = 0; i < n; i++) { const Mask *m = &MK[Si("t", i)]; y += m->base + 14; rowin(Si("t", i), X0 - 2, y, 1, WHITE, t, t0 + .06f + i * .07f, a); }
    int s = S("sub"); if (s >= 0) { y += 62; rowin(s, X0, y, 1, GR, t, t0 + .10f + n * .07f, 1); } return y;
}
static float prew(float t, float y) { int p = S("pre"); if (p < 0) return y; rowin(p, X0, y + 58, 1, (C3){.80f, .81f, .80f}, t, .2f, 1); return y + 52; }      // «почти», «около» над числом
static void src(float t) { int s = S("src"); if (s >= 0) put(s, X0, VT ? H - 250 : H - 58, 1, (C3){.46f, .48f, .50f}, ss(.5f, .9f, t), ALL); }
static void spot(float x, float y, float rx, float ry, float a) { if (DRY) return; for (int j = (int)fmaxf(0, y - ry); j < fminf(H, y + ry); j++) for (int i = (int)fmaxf(0, x - rx); i < fminf(W, x + rx); i++) { float dx = (i - x) / rx, dy = (j - y) / ry, q = 1 - dx * dx - dy * dy; if (q <= 0) continue; float k = 1 - a * q * (2 - q); float *p = dsp + (j * W + i) * 3; p[0] *= k; p[1] *= k; p[2] *= k; } }
static void room(float gx, float gy, C3 tint, float L) { if (DRY) return; for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) { float dx = (i - gx) / FOC, dy = (j - gy) / FOC, g = expf(-(dx * dx * 3.4f + dy * dy * 3.4f)) * L; float *p = acc + (j * W + i) * 3; p[0] = .0040f + tint.r * g; p[1] = .0046f + tint.g * g; p[2] = .0064f + tint.b * g; } }
static const C3 COOL = {.0095f, .0110f, .0165f}, WARM = {.0170f, .0105f, .0085f};
static V3 DU[500]; static void dust(const Cam *k, float t, float a, float w) { if (DRY) return; float x, y, z; for (int i = 0; i < 500; i++) { V3 p = add(DU[i], v3(sinf(t * .31f + i) * .5f, fmodf(t * .22f + i * .13f, 30) - 15, cosf(t * .27f + i * 2) * .5f)); if (prj(k, p, &x, &y, &z)) spl(x, y, .045f * k->F / z, fminf(22, cocf(k, z)), .32f * a * w * (.4f + .6f * sinf(i * 7.f + t * 1.3f) * sinf(i * 7.f + t * 1.3f)), i % 9 ? (C3){.75f, .82f, .9f} : ACC); } }

// ---------- карта: одна программа на все сцены с картой, различается только задание ----------
typedef struct { float t; V3 T; float D, ti, hd, px, py; } Key; static Key KF[12]; static int nkf; static float DRH, DRZ, APR = 5;
typedef struct { V3 a, b; float h, t0, d, cut; int st, ic; } Arc_; static Arc_ AR[80]; static int nar;
typedef struct { V3 p; float t0, s; int k; } Mark; static Mark MR[40]; static int nmr;
typedef struct { V3 p; int a, b, side; float t0, t1, s; } Lab; static Lab LB[40]; static int nlb;
typedef struct { V3 *p; int n, st; float t0, d; } Pol; static Pol PO[40]; static int npo;
typedef struct { int cid; V3 p; float R, t0, d, a; } HiT; static HiT HT[6]; static int nht;
typedef struct { Cloud *c; C3 col; float L, r, t0, d; int mode; } XCl; static XCl XL[8]; static int nxl;
typedef struct { int m; float t0; C3 c; } Reg; static Reg RG[64];
static V3 WC, WE, WN; static float WD, WS, WT0; static int nwp;                                 // погода: центр, ветер, частицы
static void cam_kf(float t, Cam *k) {
    int i = 0; while (i < nkf - 2 && t > KF[i + 1].t) i++; Key *a = KF + i, *b = nkf > 1 ? KF + i + 1 : a; float u = s5(lin(a->t, b->t, t)), la = logf(a->D), lb = logf(b->D), D = expf(mx(la, lb, u)), v = u; if (fabsf(la - lb) > .6f) v = 1 - (D - b->D) / (a->D - b->D);
    frame3(nrm(slerp(a->T, b->T, v)), D * expf(-DRZ * t), mx(a->ti, b->ti, u), mx(a->hd, b->hd, u) + DRH * t, .012f * sinf(t * 1.1f), W * mx(a->px, b->px, u), H * mx(a->py, b->py, u), APR * ss(1.6f, .6f, D), k);
}
static float regoff(int r, float t) { if (r < 0 || r >= 64 || !RG[r].m) return 0; float u = (t - RG[r].t0) / .55f; if (u <= 0) return 0; if (u >= 1) return 1; float f = sinf(u * 47) * sinf(u * 29 + 1); return u > .72f ? 1 : f > .1f ? .85f : .15f; }
static void mapx(const Cam *k, float t, float w) {
    float x, y, z, x2, y2, z2; float cd = sqrtf(dot(k->c, k->c)), rh = acosf(1 / cd);
    if (!DRY) for (int q = 0; q < nxl; q++) { XCl *g = XL + q; float a = ss(g->t0, g->t0 + g->d, t) * w; if (a <= 0) continue; for (int c = 0; c < g->c->nc; c++) if (cellv(k, &g->c->c[c], rh)) for (int i = g->c->c[c].s, e = i + g->c->c[c].n; i < e; i++) { float *p = g->c->p[i]; V3 v = v3(p[0], p[1], p[2]); if (dot(v, k->c) < 1.0005f || !prj(k, v, &x, &y, &z)) continue; float L = g->L * a, r = g->r; C3 col = g->col;
                if (g->mode == 1) { L *= p[3]; r = sqrtf(.27f + powf(g->r * k->F / z, 2)); } else r = sqrtf(.10f + powf(g->r * k->F / z, 2));
                if (g->mode == 2) { int ri = (int)p[3]; float o = regoff(ri, t); if (ri >= 0 && RG[ri].m) { col = cx(col, RG[ri].c, o); L *= mx(1, RG[ri].m == 2 ? .75f : .9f, o); } } if (g->mode == 3) { int ri = (int)floorf(p[3]); float I = p[3] - ri; ri -= 1; L *= I * 2; r = sqrtf(.30f + powf(g->r * k->F / z, 2)); if (ri >= 0 && RG[ri].m) L *= 1 - regoff(ri, t) * (RG[ri].m == 2 ? .97f : .60f); }
                spl(x, y, r, cocf(k, z), L, col); } }
    if (!DRY) for (int q = 0; q < npo; q++) { Pol *p = PO + q; float u = lin(p->t0, p->t0 + p->d, t); if (u <= 0) continue; float n = p->st >= 2 ? 1 : eio_(u); int m = (int)ceilf(n * (p->n - 1)); int ok = 0; x = y = 0; for (int i = 0; i <= m; i++) { float f = fminf(1, n * (p->n - 1) - (i - 1)); V3 v = i && i == m ? slerp(p->p[i - 1], p->p[i], cl(f)) : p->p[i]; v = mul(v, 1.00002f); int vi = dot(v, k->c) > 1.0003f && prj(k, v, &x2, &y2, &z2); if (vi && ok) { float he = expf(-(m - i) / (p->n * .06f + 1)) * (u < 1), co = cocf(k, z2);
                if (p->st == 0) { seg(x, y, x2, y2, 2.1f, co, (1.6f + 5 * he + .7f * (.5f + .5f * sinf(i * .35f - t * 9))) * w, cx(ACC, ACH, .35f + .6f * he)); seg(x, y, x2, y2, 11, co, .11f * w, ACC); } else if (p->st == 1) seg(x, y, x2, y2, 1.3f, co, (1.1f + 4 * he) * w, (C3){1, .93f, .84f}); else if (p->st == 3) seg(x, y, x2, y2, 1.25f, co, 1.9f * w * ss(0, 1, u), (C3){1, .20f, .14f}); else if (p->st == 4) seg(x, y, x2, y2, 1.1f, co, 1.2f * w * ss(0, 1, u), (C3){1, .55f, .12f}); else seg(x, y, x2, y2, .9f, co, .55f * w * ss(0, 1, u), (C3){1, .90f, .80f}); } ok = vi; x = x2; y = y2; } }
    for (int q = 0; q < nar; q++) { Arc_ *a = AR + q; float u = (t - a->t0) / a->d; if (u <= 0) continue; float hu = a->st == 1 ? s5(u) : cl(u) * cl(u) * .35f + cl(u) * .65f, ce = a->cut > 0 ? a->cut : 1; float fade = a->st == 1 ? 1 : 1 - .72f * ss(1.05f, 1.9f, u * (a->cut > 0 ? 1 / a->cut : 1)); int dead = hu >= ce; hu = fminf(hu, ce); float d = ang(a->a, a->b); int n = 90 + (int)(d * 260), ok = 0; x = y = 0;
        for (int i = 0; i <= n; i++) { float s = (float)i / n; if (s > hu) break; V3 v = mul(slerp(a->a, a->b, s), 1.0006f + a->h * (a->st == 2 ? 1 - s : powf(fmaxf(1e-6f, sinf(PI * s)), .85f))); int vi = prj(k, v, &x2, &y2, &z2) && !hid(k, v); float hl = expf(-(hu - s) / .11f) * (dead ? 0 : 1); if (vi && ok) seg(x, y, x2, y2, a->st == 1 ? 2.1f : 1.45f, cocf(k, z2) * .6f, ((a->st == 1 ? 1.2f : .55f) + 6 * hl) * fade * w, cx(ACC, ACH, hl)); ok = vi; x = x2; y = y2; }
        V3 v = mul(slerp(a->a, a->b, hu), 1.0006f + a->h * (a->st == 2 ? 1 - hu : powf(fmaxf(1e-6f, sinf(PI * hu)), .85f))); if (prj(k, v, &x, &y, &z) && !hid(k, v)) { float te = a->t0 + a->d * (a->cut > 0 ? a->cut : 1);
            if (!dead) { V3 v2 = mul(slerp(a->a, a->b, fmaxf(0, hu - .02f)), 1.0006f + a->h * (a->st == 2 ? 1 - hu + .02f : powf(fmaxf(1e-6f, sinf(PI * fmaxf(0, hu - .02f))), .85f))); prj(k, v2, &x2, &y2, &z2); if (a->ic >= 0) spr(a->ic, x, y, VT ? .34f : .30f, atan2f(y - y2, x - x2) + PI / 2, (C3){1, .93f, .86f}, 2.4f * w, 0); else spl(x, y, 5, 0, 9 * w, (C3){1, .74f, .62f}); glow(x, y, 62, .75f * w, ACC); }
            else { float s = t - te; if (a->cut > 0) { C3 g = {.30f, 1, .55f}; glow(x, y, 26 + 120 * eo(s / .5f, 2), 1.6f * expf(-s * 5) * w, g); float rr = 6 + 52 * eo(s / .6f, 2.4f); for (int i = 0; i < 14; i++) { float an = i * 2 * PI / 14 + q; spl(x + rr * cosf(an), y + rr * sinf(an), 1.6f, 0, 5 * expf(-s * 4.5f) * w, g); } } else if (a->st != 1) { glow(x, y, 40 + 150 * eo(s / .5f, 2), 2.0f * expf(-s * 4.5f) * w, ACC); spl(x, y, 7, 0, 14 * expf(-s * 7) * w, ACH); } } }
        if (hu >= 1 && a->st != 1) for (int r = 0; r < 2; r++) { float s = (t - a->t0 - a->d - r * .16f) / .9f, g = eo(s, 2.4f); if (s > 0 && g < .995f) ring3(k, a->b, k->focus * (.012f + .085f * g), 1.3f, 2.8f * (1 - g) * w, cx(ACC, ACH, .25f)); } }
    for (int q = 0; q < nmr; q++) { Mark *m = MR + q; float s = t - m->t0; if (s <= 0 || dot(m->p, k->c) < 1.0004f || !prj(k, m->p, &x, &y, &z)) continue; float a = ss(0, .15f, s); if (m->k != 2) { spl(x, y, 5.2f * m->s, 0, (4 + 14 * expf(-s * 7)) * a * w, cx(ACC, ACH, .75f)); glow(x, y, (52 + 90 * expf(-s * 5)) * m->s, .85f * a * w, ACC); } else spl(x, y, 4.2f * m->s, 0, 1.8f * a * w, (C3){.95f, .93f, .88f});
        if (m->k != 2) for (int r = 0; r < (m->k == 1 ? 3 : 1); r++) { float u = s - r * .22f; if (m->k == 1) u = fmodf(fmaxf(0, u), 1.5f) + (s < r * .22f ? -9 : 0); float g = eo(u / .95f, 2.4f); if (u > 0 && g < .995f) ring3(k, m->p, k->focus * m->s * (.012f + (m->k == 1 ? .16f : .075f) * g), 1.4f, 3.2f * (1 - g) * w, cx(ACC, ACH, .3f)); } }
    if (nwp && !DRY) { float a = ss(WT0, WT0 + .8f, t); uint32_t keep = sd; sd = 777; float cw = cosf(WD), sw = sinf(WD); for (int i = 0; i < nwp; i++) { float R = .30f, px = (rnd() * 2 - 1) * R, py = (rnd() * 2 - 1) * R, hh = .0008f + .020f * rnd() * rnd(), sp = WS * (.7f + .6f * rnd()), ph = rnd() * 6.28f, Lx = .3f + .7f * rnd(); float q = px + sp * t * cw + .006f * sinf(ph + t * 2), e = py + sp * t * sw + .006f * cosf(ph + t * 1.7f); q -= 2 * R * floorf((q + R) / (2 * R)); e -= 2 * R * floorf((e + R) / (2 * R)); float dt = .045f; V3 v = mul(nrm(add(WC, add(mul(WE, q), mul(WN, e)))), 1 + hh), u = mul(nrm(add(WC, add(mul(WE, q - sp * dt * cw), mul(WN, e - sp * dt * sw)))), 1 + hh); if (dot(v, k->c) < 1.001f || !prj(k, v, &x, &y, &z) || !prj(k, u, &x2, &y2, &z2)) continue; float ed = cl((R - fabsf(q)) / .06f) * cl((R - fabsf(e)) / .06f); if (hypotf(x - x2, y - y2) > 260) continue; float co = fminf(9, cocf(k, z) * 1.6f); if (co > 3 && i % 3) continue; seg(x2, y2, x, y, .85f + .010f / z * .4f, co, 1.5f * Lx * a * ed * w * (co > 3 ? 3 : 1), (C3){.62f, .82f, 1.f}); } sd = keep; }
}
static void labels(float t) {
    Cam k; cam_kf(t + SHUT / 2, &k); float x, y, z; for (int i = 0; i < nlb; i++) { Lab *l = LB + i; float ap = eo(lin(l->t0, l->t0 + .4f, t), 3); if (ap <= 0 || dot(l->p, k.c) < 1.0005f || !prj(&k, l->p, &x, &y, &z)) continue; ap *= 1 - ss(l->t1 - .25f, l->t1, t); if (ap <= 0) continue; float s = l->s, gap = 40 * s; const Mask *m = &MK[l->a], *m2 = l->b >= 0 ? &MK[l->b] : 0; float w1 = m->w * s, w2 = m2 ? m2->w * s : 0, wm = fmaxf(w1, w2), lx = l->side == 0 ? x + gap + (1 - ap) * 20 : l->side == 1 ? x - gap - wm - (1 - ap) * 20 : x - wm / 2, ly = l->side == 2 ? y - 40 * s - (m2 ? m2->h * s + 10 : 0) : l->side == 3 ? y + 40 * s + m->base * s : y + (m->base * s) / 2 - (m2 ? m2->h * s * .5f + 4 : 0);
        const float mg = VT ? 44 : 24; if (lx < mg) lx = mg; if (lx + wm > W - mg) lx = W - mg - wm; float a = ap * cl((y - 60) / 80) * cl((H - y) / 60); if (a <= 0) continue; spot(lx + wm / 2, ly + (m2 ? m2->h * s * .5f : -m->base * s * .4f), wm / 2 + 150, (m->h + (m2 ? m2->h + 10 : 0)) * s * .5f + 120, (F("labw", 0, 0) > 0 ? .55f : .28f) * a); put(l->a, l->side == 1 ? lx + wm - w1 : l->side >= 2 ? lx + (wm - w1) / 2 : lx, ly, s, WHITE, a, ALL); if (m2) put(l->b, l->side == 1 ? lx + wm - w2 : l->side >= 2 ? lx + (wm - w2) / 2 : lx, ly + m2->base * s + 14 * s, s, F("labw", 0, 0) > 0 ? (C3){.90f, .91f, .90f} : cx((C3){.97f, .96f, .94f}, (C3){sqrtf(ACC.r), sqrtf(ACC.g) * .9f, sqrtf(ACC.b) * .9f}, .52f), a, ALL); }
}
static void counter(float t, float yh) {                                                        // счётчик на карте: число (по времени или по шагам), рядом единица
    int n = Fn("cnt"); if (!n) return; yh = prew(t, yh); float t0 = F("cnt", 2, 0), t1 = F("cnt", 3, 1), v = mx(F("cnt", 0, 0), F("cnt", 1, 0), F("cnt", 4, 0) > 0 ? s5(lin(t0, t1, t)) : eo(lin(t0, t1, t), 2.6f)); int ns = Fn("steps"); float last = -9; if (ns) { v = F("cnt", 0, 0); for (int i = 0; i < ns; i++) if (t >= F("steps", i, 0)) v++, last = F("steps", i, 0); } char b[48]; fmtn(b, v, (int)F("cnt", 5, 0)); float in = eo(lin(t0 - .25f, t0 + .15f, t), 4), sc = F("cnt", 6, 1), y = yh + 30 + 210 * sc, pop = ns ? expf(-(t - last) * 9) : 0; char c[64]; snprintf(c, 64, "%s%s%s", S("pre") >= 0 ? "" : "", b, F("cnt", 7, 0) == 1 ? "%" : "");
    float x = txt(c, X0 - 6, y + (1 - in) * 40, sc * (1 + .03f * pop), cx(WHITE, (C3){1, .55f, .46f}, cl(pop)), in); int u = S("unit"); if (u >= 0) put(u, x + 24, y + (1 - in) * 40, 1, GR, in, ALL); int c2 = Fn("cnt2"); y += 64; if (S("cap") >= 0) { rowin(S("cap"), X0, y, 1, (C3){.80f, .81f, .80f}, t, t0, 1); y += 20 + F("caph", 0, 0); }
    if (c2) { int m = 0; for (int i = 0; i < c2; i++) if (t >= F("cnt2", i, 0)) m++; if (S("cap2") >= 0) { fmtn(b, m, 0); float a = ss(F("cnt2", 0, 0) - .2f, F("cnt2", 0, 0) + .1f, t); y += 92; float q = txt(b, X0 - 2, y, .36f, (C3){.45f, .95f, .62f}, a); put(S("cap2"), q + 16, y, 1, (C3){.45f, .95f, .62f}, a, ALL); } }
}
static void sc_map(float t) {
    Hi hi[6]; Cam k; cam_kf(t, &k); SUN = sunat(nrm(sub(k.c, mul(k.f, -k.focus)))); int n = 0; for (int i = 0; i < nht; i++) { float u = eo(lin(HT[i].t0, HT[i].t0 + HT[i].d, t), 2); if (u > 0) hi[n++] = (Hi){HT[i].cid, HT[i].p, HT[i].R * u, HT[i].a * (PF("hifade") ? mx(1, F("hifade", 2, 1), ss(F("hifade", 0, 0), F("hifade", 0, 0) + F("hifade", 1, 1), t)) : 1)}; }
    XTRA = mapx; world(cam_kf, t, WO.bg, hi, n); XTRA = 0; post((int)(t * FPS)); if (!DRY && F("darkL", 0, 0) > 0 && !VT) for (int j = 0; j < H; j++) for (int i = 0; i < W * .62f; i++) { float q = 1 - F("darkL", 0, 0) * (1 - ss(W * .20f, W * .60f, i)); float *p = dsp + (j * W + i) * 3; p[0] *= q; p[1] *= q; p[2] *= q; } if (VT && !DRY) for (int j = 0; j < H; j++) { float q = 1 - .62f * (1 - ss(H * .18f, H * .40f, j)); if (q < .999f) for (int i = 0; i < W * 3; i++) dsp[j * W * 3 + i] *= q; }
    if (VT) dark(H * .74f, H * .98f, .70f); else dark(H * .80f, H, .55f); labels(t); flushl(); float y = hdr(t, F("hd", 0, .15f)); counter(t, y); src(t); flushl();
}
#include "scenes2.h"

// ---------- запуск ----------
typedef struct { const char *n; void (*f)(float); } Sc;
static const Sc SCN[] = {{"map", sc_map}, SCENES2 {0, 0}};
/* время сцены по времени ролика: «warp k  t_ролика t_сцены …» — ключевые моменты сцены попадают на слова ведущего (lib.Job.pin) */
static float WA[24][2]; static int nwa = 0;
static float warp(float t) { if (nwa < 2) return t; int i = 0; while (i < nwa - 2 && t > WA[i + 1][0]) i++; float u = (t - WA[i][0]) / fmaxf(1e-4f, WA[i + 1][0] - WA[i][0]); return WA[i][1] + (WA[i + 1][1] - WA[i][1]) * (u < 0 ? 0 : u > 1 ? 1 : u); }

int main(int ac, char **av) {
    const char *J = getenv("JOB") ? getenv("JOB") : "job", *B = getenv("GEO") ? getenv("GEO") : "bin"; char fn[400], w[32], b[200], scn[24] = "map"; for (int i = 0; i < 128; i++) GL[i] = -1;
    for (int i = 0; i < 256; i++) { float x = i / 255.f; LINL[i] = x <= .04045f ? x / 12.92f : powf((x + .055f) / 1.055f, 2.4f); }
    snprintf(fn, 400, "%s/masks.bin", J); masks(fn); snprintf(fn, 400, "%s/job.txt", J); FILE *f = fopen(fn, "r"); if (!f) { perror(fn); return 1; } X0 = VT ? 64 : 110; YT = VT ? 250 : 132;
    while (fscanf(f, "%31s", w) == 1) { if (!strcmp(w, "scene")) { if (fscanf(f, "%23s", scn) != 1) return 1; } else if (!strcmp(w, "dur")) { if (fscanf(f, "%f", &DUR) != 1) return 1; }
        else if (!strcmp(w, "warp")) { if (fscanf(f, "%d", &nwa) != 1 || nwa < 2 || nwa > 24) return 1; for (int i = 0; i < nwa; i++) if (fscanf(f, "%f%f", &WA[i][0], &WA[i][1]) != 2) return 1; }
        else if (!strcmp(w, "f")) { Par *p = PR + npr++; if (npr > 159 || fscanf(f, "%23s%d", p->n, &p->k) != 2 || p->k > 96) return 1; for (int i = 0; i < p->k; i++) if (fscanf(f, "%f", &p->v[i]) != 1) return 1; }
        else if (!strcmp(w, "s")) { if (nsm > 398 || fscanf(f, "%23s%d", SM[nsm].n, &SM[nsm].id) != 2) return 1; nsm++; } else if (!strcmp(w, "g")) { int c, m; float a; if (fscanf(f, "%d%d%f", &c, &m, &a) != 3) return 1; GL[c] = m; GA[c] = a; }
        else if (!strcmp(w, "i")) { Img *m = IM + nim++; if (fscanf(f, "%23s%d%d%199s", m->n, &m->w, &m->h, b) != 4) return 1; snprintf(fn, 400, "%s/%s", J, b); FILE *g = fopen(fn, "rb"); m->mw[0] = m->w; m->mh[0] = m->h; m->mp[0] = malloc((size_t)m->w * m->h * 4); if (!g || fread(m->mp[0], (size_t)m->w * m->h * 4, 1, g) != 1) { perror(fn); return 1; } fclose(g); m->nm = 1; for (int l = 1; l < 9 && m->mw[l - 1] > 4 && m->mh[l - 1] > 4; l++) { int ww = m->mw[l - 1] / 2, hh = m->mh[l - 1] / 2, sw = m->mw[l - 1]; const uint8_t *s = m->mp[l - 1]; m->mw[l] = ww; m->mh[l] = hh; m->mp[l] = malloc((size_t)ww * hh * 4); for (int y = 0; y < hh; y++) for (int x = 0; x < ww; x++) for (int c = 0; c < 4; c++) m->mp[l][(y * ww + x) * 4 + c] = (s[(y * 2 * sw + x * 2) * 4 + c] + s[(y * 2 * sw + x * 2 + 1) * 4 + c] + s[((y * 2 + 1) * sw + x * 2) * 4 + c] + s[((y * 2 + 1) * sw + x * 2 + 1) * 4 + c] + 2) / 4; m->nm++; } }
        else if (!strcmp(w, "c")) { if (fscanf(f, "%23s%199s", XC[nxc].n, b) != 2) return 1; snprintf(fn, 400, "%s/%s", J, b); rc(fn, &XC[nxc++].c); }
        else if (!strcmp(w, "kf")) { Key *k = KF + nkf++; float lo, la; if (fscanf(f, "%f%f%f%f%f%f%f%f", &k->t, &lo, &la, &k->D, &k->ti, &k->hd, &k->px, &k->py) != 8) return 1; k->T = geo(lo, la); }
        else if (!strcmp(w, "hi")) { HiT *h = HT + nht++; float lo, la; if (fscanf(f, "%d%f%f%f%f%f%f", &h->cid, &lo, &la, &h->R, &h->t0, &h->d, &h->a) != 7) return 1; h->p = geo(lo, la); }
        else if (!strcmp(w, "arc")) { Arc_ *a = AR + nar++; float q[4]; if (fscanf(f, "%f%f%f%f%f%f%f%d%d%f", q, q + 1, q + 2, q + 3, &a->h, &a->t0, &a->d, &a->st, &a->ic, &a->cut) != 10) return 1; a->a = geo(q[0], q[1]); a->b = geo(q[2], q[3]); }
        else if (!strcmp(w, "mark")) { Mark *m = MR + nmr++; float lo, la; if (fscanf(f, "%f%f%f%f%d", &lo, &la, &m->t0, &m->s, &m->k) != 5) return 1; m->p = geo(lo, la); }
        else if (!strcmp(w, "lab")) { Lab *l = LB + nlb++; float lo, la; if (fscanf(f, "%f%f%d%d%d%f%f%f", &lo, &la, &l->a, &l->b, &l->side, &l->t0, &l->t1, &l->s) != 8) return 1; l->p = geo(lo, la); }
        else if (!strcmp(w, "pol")) { Pol *p = PO + npo++; if (fscanf(f, "%d%f%f%d", &p->st, &p->t0, &p->d, &p->n) != 4) return 1; p->p = malloc(p->n * 12); for (int i = 0; i < p->n; i++) { float lo, la; if (fscanf(f, "%f%f", &lo, &la) != 2) return 1; p->p[i] = geo(lo, la); } }
        else if (!strcmp(w, "xc")) { XCl *q = XL + nxl++; if (fscanf(f, "%31s%f%f%f%f%f%f%f%d", b, &q->col.r, &q->col.g, &q->col.b, &q->L, &q->r, &q->t0, &q->d, &q->mode) != 9) return 1; q->c = CLD(b); if (!q->c) return 1; }
        else if (!strcmp(w, "reg")) { int i; Reg r; if (fscanf(f, "%d%d%f%f%f%f", &i, &r.m, &r.t0, &r.c.r, &r.c.g, &r.c.b) != 6 || i > 63) return 1; RG[i] = r; }
        else { fprintf(stderr, "неизвестное слово: %s\n", w); return 1; } }
    fclose(f); if (PF("acc")) { ACC = (C3){F("acc", 0, 1), F("acc", 1, 0), F("acc", 2, 0)}; ACH = (C3){F("acc", 3, 1), F("acc", 4, .5f), F("acc", 5, .4f)}; }
    X0 = F("x0", 0, X0); YT = F("yt", 0, YT);      // короткие: рубрика ниже кнопок площадки
    if (PF("wo")) { WO.land = F("wo", 0, 1); WO.fine = F("wo", 1, 1); WO.lights = F("wo", 2, 1); WO.border = F("wo", 3, 1); WO.roads = F("wo", 4, 1); WO.rivers = F("wo", 5, 1); } DRH = F("drift", 0, 0); DRZ = F("drift", 1, 0); APR = F("ap", 0, 5); if (PF("wind")) { WC = geo(F("wind", 0, 0), F("wind", 1, 0)); WE = nrm(cross(v3(0, 0, 1), WC)); WN = cross(WC, WE); WD = F("wind", 2, 0) * PI / 180; WS = F("wind", 3, .1f); nwp = (int)F("wind", 4, 6000); WT0 = F("wind", 5, 0); }
    if (!strcmp(scn, "map") || F("geo", 0, 0) > 0) { snprintf(fn, 400, "%s/coarse.bin", B); rc(fn, &Cc); snprintf(fn, 400, "%s/fine.bin", B); rc(fn, &Cf); snprintf(fn, 400, "%s/lights.bin", B); rc(fn, &Cl); snprintf(fn, 400, "%s/lines.bin", B); nline = lines_(fn, &LN); }
    stars(); for (int i = 0; i < 500; i++) DU[i] = v3((rnd() - .5f) * 40, rnd() * 30 - 15, (rnd() - .5f) * 36); const Sc *s = SCN; while (s->n && strcmp(s->n, scn)) s++; if (!s->n) { fprintf(stderr, "нет сцены %s\n", scn); return 1; }
    int a = ac > 1 ? atoi(av[1]) : 0, e = ac > 2 ? atoi(av[2]) : (int)(DUR * FPS + .5f), st = ac > 3 ? atoi(av[3]) : 1; uint8_t *o = malloc(W * H * 3); int tag = S("tag"), tag2 = S("tagn");
    for (int i = a; i < e; i += st) { float t = warp(i / (float)FPS);
#ifdef TRACE
        TFR = i; s->f(t); continue;
#endif
        memset(acc, 0, sizeof acc); s->f(t); if (tag >= 0) { put(tag, W - 60 - MK[tag].w, VT ? 118 : 84, 1, (C3){.62f, .63f, .63f}, .95f, ALL); put(tag2, W - 60 - MK[tag].w - 14 - MK[tag2].w, VT ? 118 : 84, 1, (C3){.95f, .30f, .26f}, 1, ALL); flushl(); }
        for (int q = 0; q < W * H * 3; q++) { float v = dsp[q] + .5f; o[q] = v < 0 ? 0 : v > 255 ? 255 : (uint8_t)v; } if (fwrite(o, W * H * 3, 1, stdout) != 1) return 1; }
    return 0;
}
