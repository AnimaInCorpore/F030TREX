// Minimal PlayStation runner for one PS-X EXE, with the disc it reads from if need be. Reference capture only.
// GTE: MAME's gte.cpp (BSD-3-Clause, smf). Boots a real BIOS image to the shell entry, then side-loads the EXE.
#include "emu.h"
#include "gte.h"
#include <vector>
#include <cmath>
#include <string>
static u8 ram[2<<20], bios[512<<10], scr[1024], spuram[512<<10]; static u16 vram[512][1024]; static u16 spureg[0x200];
static u32 r[33], pc, npc, hi, lo, sr, cause, epc, badv; static u32 istat, imask; static gte g;
static u64 cyc; static u32 dpcr=0x07654321, dicr; struct Dma{u32 madr,bcr,chcr;} dma[7];
static bool slot, nslot; static u32 curpc;
static int ldr=32; static u32 ldv; // pending load
static u32 biu; static FILE*tty=stderr; static bool loaded=false; static u32 gpval; static int frameno=-1; static u64 kon_n;
static FILE*flog; static std::string outdir; static int maxframes=300; static int dumpfrom=0; static bool prims=false,corners=false; static FILE*pf,*cf; static FILE*spuf;
static u16 padstate=0xffff; struct PadEv{int f;u16 v;}; static std::vector<PadEv> padev; static bool pad_present=true;
static void irq(int n){istat|=1u<<n;}
// ---------------------------------------------------------------- GPU
namespace gpu{
 u32 stat=0x14802000; u32 fifo[16]; int fn=0, need=0; u32 texwin=0; int cx0=0,cy0=0,cx1=0,cy1=0,ox=0,oy=0; u32 dispstart=0,hr=0,vr=0; u32 mode=0; u32 rd=0;
 int xfer=0; int tx,ty,tw,th,ti,tn; bool pline=false; u32 plc; int plx,ply; bool plg; u64 busy=0; u64 px_tex=0,px_all=0,npoly=0;
 static const int dt[4][4]={{-4,0,-3,1},{2,-2,3,-1},{-3,1,-4,0},{3,-1,2,-2}};
 inline int sx11(u32 v){return (s32)(v<<21)>>21;}
 inline u8 dith(int v,int x,int y,bool on){ v+= on?dt[y&3][x&3]:0; if(v<0)v=0; if(v>255)v=255; return v>>3; }
 inline u16 texel(int u,int v,int clutx,int cluty){
  int mx=(texwin&31)*8,my=(texwin>>5&31)*8,oxw=(texwin>>10&31)*8,oyw=(texwin>>15&31)*8; u=(u&~mx)|(oxw&mx); v=(v&~my)|(oyw&my); u&=255; v&=255;
  int px=(stat&15)*64, py=(stat>>4&1)*256, m=stat>>7&3; 
  if(m==0){u16 w=vram[(py+v)&511][(px+(u>>2))&1023]; return vram[cluty][(clutx+((w>>((u&3)*4))&15))&1023];}
  if(m==1){u16 w=vram[(py+v)&511][(px+(u>>1))&1023]; return vram[cluty][(clutx+((w>>((u&1)*8))&255))&1023];}
  return vram[(py+v)&511][(px+u)&1023]; }
 inline void plot(int x,int y,u16 c,bool semi){ u16&d=vram[y&511][x&1023]; if((stat>>12&1)&&(d&0x8000))return;
  if(semi){int b=stat>>5&3; int o=0; for(int s=0;s<15;s+=5){int B=d>>s&31,F=c>>s&31,v; v=b==0?(B+F)>>1:b==1?B+F:b==2?B-F:B+(F>>2); if(v<0)v=0;if(v>31)v=31; o|=v<<s;} c=(c&0x8000)|o;}
  d=c|((stat>>11&1)<<15); px_all++; }
 struct V{int x,y,r,g,b,u,v;};
 static inline s64 mkx(s32 x){return ((s64)x<<32)+((1LL<<32)-(1<<11));}
 static inline s64 mks(s32 dx,s32 dy){s64 e=(s64)dx<<32; if(e<0)e-=dy-1; if(e>0)e+=dy-1; return e/dy;}
 // Same span set-up and interpolation as Mednafen's software renderer describes for the real GPU.
 void tri(V a,V b,V c,bool gour,bool tex,bool raw,bool semi,int clutx,int cluty){
  V v[3]={a,b,c}; int cv; if(v[1].x<=v[0].x) cv= v[2].x<=v[1].x?4:2; else cv= v[2].x<v[0].x?4:1;
  if(v[2].y<v[1].y){std::swap(v[2],v[1]); cv=((cv>>1)&2)|((cv<<1)&4)|(cv&1);}
  if(v[1].y<v[0].y){std::swap(v[1],v[0]); cv=((cv>>1)&1)|((cv<<1)&2)|(cv&4);}
  if(v[2].y<v[1].y){std::swap(v[2],v[1]); cv=((cv>>1)&2)|((cv<<1)&4)|(cv&1);}
  int k=cv>>1; if(v[0].y==v[2].y)return; if(abs(v[2].x-v[0].x)>=1024||abs(v[2].x-v[1].x)>=1024||abs(v[1].x-v[0].x)>=1024||v[2].y-v[0].y>=512)return;
  s64 den=(s64)(v[1].x-v[0].x)*(v[2].y-v[1].y)-(s64)(v[2].x-v[1].x)*(v[1].y-v[0].y); if(!den)return; npoly++;
  u32 dx[5],dy[5],ig[5]; auto C=[&](int i,int q){V&w=v[q]; return i==0?w.r:i==1?w.g:i==2?w.b:i==3?w.u:w.v;};
  for(int i=0;i<5;i++){ s64 A=C(i,0),B=C(i,1),D=C(i,2); dx[i]=(u32)((((B-A)*(v[2].y-v[1].y)-(D-B)*(v[1].y-v[0].y))*4096)/den)<<12; dy[i]=(u32)((((s64)(v[1].x-v[0].x)*(D-B)-(s64)(v[2].x-v[1].x)*(B-A))*4096)/den)<<12;
   ig[i]=((u32)(C(i,k)<<12)+(1<<11))<<12; ig[i]+=dx[i]*(u32)-v[k].x+dy[i]*(u32)-v[k].y; }
  s64 bc=mkx(v[0].x),bs=mks(v[2].x-v[0].x,v[2].y-v[0].y),us=0,ls=0; bool rf; if(v[1].y==v[0].y)rf=v[1].x>v[0].x; else{us=mks(v[1].x-v[0].x,v[1].y-v[0].y); rf=us>bs;} if(v[2].y!=v[1].y)ls=mks(v[2].x-v[1].x,v[2].y-v[1].y);
  bool dit=stat>>9&1; 
  auto span=[&](int y,int xs,int xe){ if(y<cy0||y>cy1)return; if(xs<cx0)xs=cx0; if(xe>cx1+1)xe=cx1+1; if(xs>=xe)return; busy+=(xe-xs)*(tex?2:1)+ (tex?0:0); u32 q[5]; for(int i=0;i<5;i++)q[i]=ig[i]+dx[i]*(u32)xs+dy[i]*(u32)y;
   for(int x=xs;x<xe;x++){ int R=q[0]>>24,G=q[1]>>24,B=q[2]>>24; if(tex){ u16 t=texel(q[3]>>24,q[4]>>24,clutx,cluty); if(t){ px_tex++; if(!raw){ t=(t&0x8000)|dith((t&31)*R>>4,x,y,dit)|dith((t>>5&31)*G>>4,x,y,dit)<<5|dith((t>>10&31)*B>>4,x,y,dit)<<10; } plot(x,y,t,semi&&(t&0x8000)); } }
    else{ bool d2=dit&&gour; u16 t=dith(R,x,y,d2)|dith(G,x,y,d2)<<5|dith(B,x,y,d2)<<10; plot(x,y,t,semi);} for(int i=0;i<5;i++)q[i]+=dx[i]; } };
  s64 X[2]; X[rf]=mkx(v[0].x); X[!rf]=bc; for(int y=v[0].y;y<v[1].y;y++){span(y,X[0]>>32,X[1]>>32); X[rf]+=us; X[!rf]+=bs;}
  X[rf]=mkx(v[1].x); X[!rf]=bc+(s64)(v[1].y-v[0].y)*bs; for(int y=v[1].y;y<v[2].y;y++){span(y,X[0]>>32,X[1]>>32); X[rf]+=ls; X[!rf]+=bs;}
 }
 void line(V a,V b,bool gour,bool semi){int n=std::max(abs(b.x-a.x),abs(b.y-a.y)); if(abs(b.x-a.x)>=1024||abs(b.y-a.y)>=512)return; for(int i=0;i<=n;i++){double t=n?(double)i/n:0; int x=(int)floor(a.x+(b.x-a.x)*t+.5),y=(int)floor(a.y+(b.y-a.y)*t+.5); if(x<cx0||x>cx1||y<cy0||y>cy1)continue; bool d=stat>>9&1; int R=a.r+(b.r-a.r)*t,G=a.g+(b.g-a.g)*t,B=a.b+(b.b-a.b)*t; plot(x,y,dith(R,x,y,d)|dith(G,x,y,d)<<5|dith(B,x,y,d)<<10,semi);}}
 int size(u32 c){int o=c>>24; switch(o>>5){case 1:{int n=o&8?4:3; return 1+n+(o&4?n:0)+(o&16?n-1:0);} case 2:return o&16?4:3; case 3:return 2+(o&4?1:0)+((o>>3&3)==0?1:0); case 4:return 4; case 5:case 6:return 3; default:return o==2?3:1;}}
 // for `corners`: a rectangle of VRAM that has changed outside the two pictures, in the order of drawing
 void changed(int x,int y,int w,int h){ if(!cf||frameno<dumpfrom||(x+w<=320&&y+h<=480))return; u32 m[5]={0xfffffffeu,(u32)x,(u32)y,(u32)w,(u32)h}; fwrite(m,4,5,cf); static std::vector<u16> d; d.assign((w*h+1)&~1,0); for(int Y=0;Y<h;Y++)for(int X=0;X<w;X++)d[Y*w+X]=vram[(y+Y)&511][(x+X)&1023]; fwrite(d.data(),2,d.size(),cf); }
 void exec(){ u32 c=fifo[0]; int o=c>>24;
  if(pf&&frameno>=dumpfrom&&(o>>5)>=1&&(o>>5)<=3){fwrite(&need,4,1,pf);fwrite(fifo,4,need,pf);}
  switch(o>>5){
  case 1:{int n=o&8?4:3; V v[4]; int i=1; bool gr=o&16,tx=o&4; int clx=0,cly=0; for(int k=0;k<n;k++){u32 col=k==0||!gr?c:fifo[i++]; v[k].r=col&255;v[k].g=col>>8&255;v[k].b=col>>16&255; u32 p=fifo[i++]; v[k].x=sx11(p)+ox;v[k].y=sx11(p>>16)+oy; if(tx){u32 t=fifo[i++]; v[k].u=t&255;v[k].v=t>>8&255; if(k==0){clx=(t>>16&63)*16;cly=t>>22&511;} if(k==1)stat=(stat&~0x9ff)|(t>>16&0x1ff);} else v[k].u=v[k].v=0;}
    busy+=tx?(gr?496:226):(gr?334:46); bool raw=tx&&(o&1); tri(v[0],v[1],v[2],gr,tx,raw,o&2,clx,cly); if(n==4)tri(v[1],v[2],v[3],gr,tx,raw,o&2,clx,cly); break;}
  case 2:{V a,b; a.r=c&255;a.g=c>>8&255;a.b=c>>16&255; int i=1; u32 p=fifo[i++]; a.x=sx11(p)+ox;a.y=sx11(p>>16)+oy; b=a; if(o&16){u32 q=fifo[i++];b.r=q&255;b.g=q>>8&255;b.b=q>>16&255;} p=fifo[i++]; b.x=sx11(p)+ox;b.y=sx11(p>>16)+oy; line(a,b,o&16,o&2); if(o&8){pline=true;plc=c;fifo[8]=b.r|b.g<<8|b.b<<16;plx=b.x;ply=b.y;plg=o&16;} break;}
  case 3:{int i=1; u32 p=fifo[i++]; int x=sx11(p)+ox,y=sx11(p>>16)+oy,u=0,vv=0,clx=0,cly=0,w,h; if(o&4){u32 t=fifo[i++];u=t&255;vv=t>>8&255;clx=(t>>16&63)*16;cly=t>>22&511;} switch(o>>3&3){case 0:w=fifo[i]&1023;h=fifo[i]>>16&511;break;case 1:w=h=1;break;case 2:w=h=8;break;default:w=h=16;}
    busy+=w*h; for(int Y=0;Y<h;Y++)for(int X=0;X<w;X++){int px=x+X,py=y+Y; if(px<cx0||px>cx1||py<cy0||py>cy1)continue; if(o&4){u16 t=texel(u+X,vv+Y,clx,cly); if(!t)continue; if(!(o&1))t=(t&0x8000)|dith((t&31)*(c&255)>>4,0,0,0)|dith((t>>5&31)*(c>>8&255)>>4,0,0,0)<<5|dith((t>>10&31)*(c>>16&255)>>4,0,0,0)<<10; plot(px,py,t,(o&2)&&(t&0x8000));} else plot(px,py,(c>>3&31)|(c>>11&31)<<5|(c>>19&31)<<10,o&2);} break;}
  case 4:{int sx=fifo[1]&1023,sy=fifo[1]>>16&511,dx=fifo[2]&1023,dy=fifo[2]>>16&511,w=((fifo[3]-1)&1023)+1,h=(((fifo[3]>>16)-1)&511)+1; for(int Y=0;Y<h;Y++)for(int X=0;X<w;X++)vram[(dy+Y)&511][(dx+X)&1023]=vram[(sy+Y)&511][(sx+X)&1023]; changed(dx,dy,w,h); break;}
  case 5:case 6:{tx=fifo[1]&1023;ty=fifo[1]>>16&511;tw=((fifo[2]-1)&1023)+1;th=(((fifo[2]>>16)-1)&511)+1;ti=0;tn=tw*th;xfer=(o>>5)==5?1:2; break;}
  default: if(o==2){int x=fifo[1]&0x3f0,y=fifo[1]>>16&511,w=((fifo[2]&1023)+15)&~15,h=fifo[2]>>16&511; busy+=w*h/8; u16 k=(c>>3&31)|(c>>11&31)<<5|(c>>19&31)<<10; for(int Y=0;Y<h;Y++)for(int X=0;X<w;X++)vram[(y+Y)&511][(x+X)&1023]=k;}
   else if(o==0xe1){stat=(stat&~0x7ff)|(c&0x7ff);} else if(o==0xe2)texwin=c&0xfffff; else if(o==0xe3){cx0=c&1023;cy0=c>>10&511;} else if(o==0xe4){cx1=c&1023;cy1=c>>10&511;} else if(o==0xe5){ox=sx11(c);oy=sx11(c>>11);} else if(o==0xe6)stat=(stat&~0x1800)|((c&3)<<11);
  } }
 void gp0(u32 w){ if(xfer==1){for(int k=0;k<2;k++){ if(ti<tn){vram[(ty+ti/tw)&511][(tx+ti%tw)&1023]=k?w>>16:w; ti++;}} if(ti>=tn){xfer=0;changed(tx,ty,tw,th);} return;}
  if(pline){ if((w&0xf000f000)==0x50005000){pline=false;return;} static u32 pc_; static bool hc=false; if(plg&&!hc){pc_=w;hc=true;return;} V a,b; u32 oc=fifo[8]; a.r=oc&255;a.g=oc>>8&255;a.b=oc>>16&255;a.x=plx;a.y=ply; u32 nc=plg?pc_:plc; hc=false; b.r=nc&255;b.g=nc>>8&255;b.b=nc>>16&255;b.x=sx11(w)+ox;b.y=sx11(w>>16)+oy; line(a,b,plg,plc>>25&1); plx=b.x;ply=b.y;fifo[8]=nc&0xffffff; return;}
  if(fn==0)need=size(w); fifo[fn++]=w; if(fn>=need){int n=need; exec(); (void)n; fn=0;} }
 void dump(){ // the page now being shown
  frameno++; if(pf){/*MARK*/u32 m[2]={0xffffffffu,(u32)frameno};fwrite(m,4,2,pf);} if(cf){u32 m[2]={0xffffffffu,(u32)frameno};fwrite(m,4,2,cf); if(frameno==dumpfrom)changed(0,0,1024,512);} if(flog)fprintf(flog,"frame %d cycle %llu disp %d,%d mode %02x poly %llu tex %llu px %llu\n",frameno,(unsigned long long)cyc,dispstart&1023,dispstart>>10&511,mode,(unsigned long long)npoly,(unsigned long long)px_tex,(unsigned long long)px_all); npoly=px_tex=px_all=0;
  static FILE*f=0; if(spuf||frameno<dumpfrom){for(auto&e:padev)if(e.f==frameno)padstate=e.v;return;} if(!f)f=fopen((outdir+"/frames.bin").c_str(),"wb"); int w=(mode&0x40)?368:(const int[]){256,320,512,640}[mode&3],h=240; static u16 row[1024]; for(int y=0;y<h;y++){for(int x=0;x<w;x++)row[x]=vram[((dispstart>>10&511)+y)&511][((dispstart&1023)+x)&1023]; fwrite(row,2,w,f);} fflush(f);
  for(auto&e:padev)if(e.f==frameno)padstate=e.v; }
 u32 lastdisp=~0u;
 void gp1(u32 w){ int o=w>>24; switch(o){case 0:stat=0x14802000;fn=0;xfer=0;pline=false;cx0=cy0=cx1=cy1=ox=oy=0;texwin=0;mode=0;dispstart=0;break; case 1:fn=0;xfer=0;break; case 2:stat&=~(1<<24);break; case 3:stat=(stat&~(1<<23))|((w&1)<<23);break; case 4:stat=(stat&~(3<<29))|((w&3)<<29);break; case 5:dispstart=w&0x7ffff; if(loaded&&dispstart!=lastdisp){lastdisp=dispstart;dump();} break; case 6:hr=w;break; case 7:vr=w;break; case 8:mode=w&0xff; stat=(stat&~0x7f4000)|((w&0x3f)<<17)|((w&0x40)<<10)|((w&0x80)<<7);break; case 0x10:{int q=w&15; rd= q==2?texwin:q==3?(cx0|cy0<<10):q==4?(cx1|cy1<<10):q==5?((ox&2047)|(oy&2047)<<11):q==7?2:rd;}break;} }
 u32 read(){ if(xfer==2){u32 v=0; for(int k=0;k<2;k++)if(ti<tn){v|=(u32)vram[(ty+ti/tw)&511][(tx+ti%tw)&1023]<<(16*k);ti++;} if(ti>=tn)xfer=0; return v;} return rd; }
 u64 busyuntil=0; u64 lines=0; bool odd=false;
 u32 status(){ u32 s=stat&~((1u<<26)|(1u<<27)|(1u<<28)|(1u<<31)|(1u<<25)); if(cyc>=busyuntil)s|=1u<<26; s|=1u<<28; if(xfer==2)s|=1u<<27; int d=s>>29&3; if(d==1||d==2)s|=1u<<25; if(d==3&&(s>>27&1))s|=1u<<25; if(odd)s|=1u<<31; return s; }
 void settle(){ // GPU clock 53.2 MHz against the CPU's 33.87
  if(busy){u64 c=busy*7/11; if(busyuntil<cyc)busyuntil=cyc; busyuntil+=c; busy=0;} }
}
// ---------------------------------------------------------------- DMA, timers, pad, CD
static u32 rd32(u32 a); static void wr32(u32 a,u32 v);
static void dmairq(int c){ if(dicr>>(16+c)&1){dicr|=1u<<(24+c); if(dicr>>23&1){dicr|=1u<<31;irq(3);}} }
static u8 cdbyte(); static void cornerlog(u32 a,u32 n);
static u64 dmacost=0;
static void dorun(int c){ Dma&d=dma[c]; bool to=d.chcr&1; int step=d.chcr&2?-4:4; int sm=d.chcr>>9&3; u32 a=d.madr&0x1ffffc;
 if(c==6){u32 n=d.bcr&0xffff; if(!n)n=0x10000; while(n--){*(u32*)(ram+a)=n?((a-4)&0x1fffff):0xffffff; a=(a-4)&0x1ffffc; dmacost++;}}
 else if(c==2&&sm==2){u32 p=d.madr&0x1ffffc; int guard=0; for(;;){u32 h=*(u32*)(ram+p); u32 n=h>>24; cornerlog((p+4)&0x1ffffc,n); for(u32 i=0;i<n;i++)gpu::gp0(*(u32*)(ram+((p+4+4*i)&0x1ffffc))); dmacost+=n+1; if((h&0x800000)||++guard>200000)break; p=h&0x1ffffc;} d.madr=0xffffff;}
 else{u32 n=sm==0?(d.bcr&0xffff?d.bcr&0xffff:0x10000):(d.bcr&0xffff)*(d.bcr>>16); static u32 spa; if(c==4)spa=spureg[0x1a6/2]*8; for(u32 i=0;i<n;i++){ if(c==2){ if(to)gpu::gp0(*(u32*)(ram+a)); else *(u32*)(ram+a)=gpu::read(); } else if(c==4&&to){memcpy(spuram+(spa&0x7fffc),ram+a,4);spa+=4;} else if(c==3&&!to){u32 w=cdbyte();w|=cdbyte()<<8;w|=cdbyte()<<16;w|=(u32)cdbyte()<<24;*(u32*)(ram+a)=w;} else if(!to)*(u32*)(ram+a)=0; a=(a+step)&0x1ffffc; } dmacost+=n; if(sm)d.madr=a;}
 gpu::settle(); d.chcr&=~0x11000000u; dmairq(c); }
struct Tm{u32 cnt,mode,tgt; u64 rem; bool fired;} tm[3];
static void ticktimers(u32 n){ for(int i=0;i<3;i++){Tm&t=tm[i]; u32 div=1; int src=t.mode>>8&3; if(i==0&&(src&1))div=5; if(i==1&&(src&1))div=2168; if(i==2&&(src&2))div=8; if(i==2&&(t.mode&1)&&((t.mode>>1&3)==0||(t.mode>>1&3)==3))continue; t.rem+=n; u64 k=t.rem/div; if(!k)continue; t.rem-=k*div; u64 v=t.cnt+k; bool hit=false; if(t.tgt&&t.cnt<t.tgt&&v>=t.tgt){t.mode|=1<<11; if(t.mode&0x10)hit=true; if(t.mode&8)v=v%t.tgt;} if(v>0xffff){t.mode|=1<<12; if(t.mode&0x20)hit=true; v&=0xffff;} t.cnt=v; if(hit&&(!t.fired||(t.mode&0x40))){t.fired=true;irq(4+i);} } }
static u16 sctrl,smode,sbaud; static u8 srx=0xff; static bool srxf=false; static int sst=0; static u64 sirqat=0; static bool sirq=false; static bool pads=false;
static void siotx(u8 v){ srx=0xff; bool ack=false; if((sctrl&2)&&!(sctrl&0x2000)&&pad_present){ switch(sst){case 0: if(v==1){srx=0xff;ack=true;sst=1;} else sst=-1; break; case 1: if(v==0x42){srx=0x41;ack=true;sst=2;}else sst=-1;break; case 2:srx=0x5a;ack=true;sst=3;break; case 3:srx=padstate&255;ack=true;sst=4;break; case 4:srx=padstate>>8;sst=5;break; default:break;} } srxf=true; if(ack)sirqat=cyc+1100; }

// CD controller: enough of it for libcd's file reads, audio play without sound
#include <deque>
static u8 cdidx,cdie=0x1f,cdif; static std::vector<u8> cdresp,cdpar; static size_t cdrp; static u8 cdmode_; static FILE*cdf; static u32 cdloc,cdpos; static bool cdread,cdplay; static u64 cdnextsec,cdt0; static u8 secbuf[2352],dfifo[2352]; static u32 dfp,dfn; static FILE*cdlog; static u32 trk[16]; static int ntrk;
struct CdEv{u64 t; u8 i; std::vector<u8> r;}; static std::deque<CdEv> cdq; static u64 cdlast;
static u8 bcd(u32 v){return v/10*16+v%10;} static u32 unb(u8 v){return (v>>4)*10+(v&15);}
static u8 cdst(){return 2|(cdread?0x20:0)|(cdplay?0x80:0);}
static void cdput(u64 dt,u8 i,std::vector<u8> r){u64 t=cyc+dt; if(!cdq.empty()&&cdq.back().t+2000>t)t=cdq.back().t+2000; cdq.push_back({t,i,r});}
static u32 cdnow(){return cdplay?cdpos+(u32)((cyc-cdt0)/451584):cdpos;}
static void cdcmd(u8 c){ if(cdlog&&loaded){fprintf(cdlog,"%llu f%d cmd %02x",(unsigned long long)cyc,frameno,c);for(u8 b:cdpar)fprintf(cdlog," %02x",b);fprintf(cdlog,"\n");}
 std::vector<u8> p=cdpar; cdpar.clear();
 if(!cdf||!loaded){ if(c==0x19)cdput(30000,3,{0x94,0x09,0x19,0xc0}); else {cdput(30000,3,{2}); if(c==0x1a)cdput(60000,5,{8,0x40,0,0,0,0,0,0}); else if(c==0x0a||c==9||c==7||c==0x15||c==0x16)cdput(60000,2,{2});} return; }
 switch(c){
 case 2:if(p.size()>=3)cdloc=(unb(p[0])*60+unb(p[1]))*75+unb(p[2])-150; cdput(30000,3,{cdst()});break;
 case 3:if(p.size()&&p[0]){int t=unb(p[0]);cdpos=trk[t<=ntrk?t:1];}else cdpos=cdloc; cdread=false;cdplay=true;cdt0=cyc;cdput(30000,3,{cdst()});break;
 case 6:case 0x1b:cdpos=cdloc;cdplay=false;cdput(30000,3,{cdst()});cdread=true;cdnextsec=cyc+400000;break;
 case 8:case 9:cdput(30000,3,{cdst()});cdpos=cdnow();cdread=cdplay=false;cdput(200000,2,{cdst()});break;
 case 0x0a:cdread=cdplay=false;cdmode_=0;cdput(30000,3,{cdst()});cdput(200000,2,{cdst()});break;
 case 0x0e:if(p.size())cdmode_=p[0];cdput(30000,3,{cdst()});break;
 case 0x10:cdput(30000,3,{secbuf[12],secbuf[13],secbuf[14],secbuf[15],secbuf[16],secbuf[17],secbuf[18],secbuf[19]});break;
 case 0x11:{u32 q=cdnow();int t=1;while(t<ntrk&&trk[t+1]<=q)t++;u32 e=q-trk[t],a=q+150;cdput(30000,3,{bcd(t),1,bcd(e/4500),bcd(e/75%60),bcd(e%75),bcd(a/4500),bcd(a/75%60),bcd(a%75)});break;}
 case 0x13:cdput(30000,3,{cdst(),1,bcd(ntrk)});break;
 case 0x14:{int t=p.size()?unb(p[0]):0;u32 a=trk[t==0||t>ntrk?ntrk+1:t]+150;cdput(30000,3,{cdst(),bcd(a/4500),bcd(a/75%60)});break;}
 case 0x15:case 0x16:cdpos=cdloc;cdput(30000,3,{cdst()});cdput(300000,2,{cdst()});break;
 case 0x19:cdput(30000,3,{0x94,0x09,0x19,0xc0});break;
 case 0x1a:cdput(30000,3,{cdst()});cdput(60000,2,{2,0,0x20,0,'S','C','E','A'});break;
 case 0x1e:cdput(30000,3,{cdst()});cdput(200000,2,{cdst()});break;
 default:cdput(30000,3,{cdst()});break;} }
static void cdtick(){ if(cdread&&cyc>=cdnextsec&&cdq.empty()&&!cdif){ fseek(cdf,cdpos*2352L,0); fread(secbuf,1,2352,cdf); cdpos++; cdnextsec=cyc+((cdmode_&0x80)?225792:451584); cdq.push_back({cyc,1,{cdst()}}); }
 if(!cdq.empty()&&!cdif&&cyc>=cdq.front().t&&cyc>=cdlast+3000){ cdresp=cdq.front().r;cdrp=0;cdif=cdq.front().i;cdq.pop_front(); if(cdie&cdif)irq(2);} }
static u8 cdbyte(){return dfp<dfn?dfifo[dfp++]:0;}
static u32 ioread(u32 a,int sz){ if(a>=0x1f801c00&&a<0x1f802000){u32 o=(a-0x1f801c00)/2; u16 v=spureg[o]; if(a==0x1f801dae)v=(spureg[0x1aa/2]&0x3f); if(sz==4)return v|(u32)spureg[o+1]<<16; return v;}
 switch(a&~3u){case 0x1f801070:return istat>>((a&3)*8);case 0x1f801074:return imask>>((a&3)*8);case 0x1f8010f0:return dpcr;case 0x1f8010f4:return dicr>>((a&3)*8);case 0x1f801810:return gpu::read();case 0x1f801814:return gpu::status();case 0x1f801060:return 0xb88;case 0x1f801014:return 0x200931e1;}
 if(a>=0x1f801080&&a<0x1f8010f0){Dma&d=dma[(a>>4&15)-8]; u32 v=(a&12)==0?d.madr:(a&12)==4?d.bcr:d.chcr; return v>>((a&3)*8);}
 if(a>=0x1f801100&&a<0x1f801130){Tm&t=tm[a>>4&3]; int w=a&12; if(w==0)return t.cnt; if(w==4){u32 v=t.mode|0x400;t.mode&=~0x1800;return v;} return t.tgt;}
 if(a==0x1f801040){srxf=false;return srx;} if(a==0x1f801044)return 5|(srxf?2:0)|(sirq?0x200:0); if(a==0x1f801048)return smode; if(a==0x1f80104a)return sctrl; if(a==0x1f80104e)return sbaud;
 if(a>=0x1f801800&&a<=0x1f801803){switch(a&3){case 0:return cdidx|(cdpar.empty()?8:0)|0x10|(cdrp<cdresp.size()?0x20:0)|(dfp<dfn?0x40:0);case 1:return cdrp<cdresp.size()?cdresp[cdrp++]:0;case 2:{u32 v=cdbyte();if(sz>1)v|=cdbyte()<<8;return v;}default:return (cdidx&1)?(0xe0|cdif):(0xe0|cdie);}}
 return 0; }
static void iowrite(u32 a,u32 v,int sz){ if(a>=0x1f801c00&&a<0x1f802000){u32 o=(a-0x1f801c00)/2; if(spuf){u32 m[3]={(u32)(cyc>>8),a&0xfff,sz==4?v:(v&0xffff)};if(sz==4)m[1]|=0x10000;fwrite(m,4,3,spuf);} spureg[o]=v; if(sz==4)spureg[o+1]=v>>16; if((a==0x1f801d88||a==0x1f801d8a)&&(v&0xffffff)&&flog&&loaded)fprintf(flog,"kon frame %d cycle %llu %08x@%x\n",frameno,(unsigned long long)cyc,v,a&0xfff); if(a==0x1f801da8){} return;}
 if(sz<4&&(a&~3u)>=0x1f801070&&(a&~3u)<0x1f801130&&!((a&~3u)>=0x1f801100)){u32 sh=(a&3)*8; if((a&~3u)==0x1f801070){istat&=(v<<sh)|~((sz==1?0xffu:0xffffu)<<sh);return;} if((a&~3u)==0x1f801074){u32 m=(sz==1?0xffu:0xffffu)<<sh; imask=(imask&~m)|((v<<sh)&m);return;} if((a&~3u)==0x1f8010f4){u32 m=(sz==1?0xffu:0xffffu)<<sh; v=((dicr&0x00ffffff)&~m)|((v<<sh)&m);a&=~3u;} else if((a&~3u)==0x1f8010f0){u32 m=(sz==1?0xffu:0xffffu)<<sh; dpcr=(dpcr&~m)|((v<<sh)&m);return;} else {v<<=sh;a&=~3u;}}
 switch(a){case 0x1f801070:istat&=v;return;case 0x1f801074:imask=v&0x7ff;return;case 0x1f8010f0:dpcr=v;return;case 0x1f8010f4:{u32 f=dicr&0x7f000000&~(v&0x7f000000); dicr=(v&0x00ff803f)|f; if((dicr&0x8000)||((dicr>>23&1)&&((dicr>>16)&(dicr>>24)&0x7f)))dicr|=1u<<31; return;}
 case 0x1f801810:gpu::gp0(v);gpu::settle();return;case 0x1f801814:gpu::gp1(v);return;}
 if(a>=0x1f801080&&a<0x1f8010f0){int c=(a>>4&15)-8; Dma&d=dma[c]; if((a&12)==0)d.madr=v&0xffffff; else if((a&12)==4)d.bcr=v; else{d.chcr=c==6?((v&0x51000000)|2):v; if((d.chcr>>24&1)&&(dpcr>>(c*4+3)&1)&&((d.chcr>>9&3)||(d.chcr>>28&1)))dorun(c);} return;}
 if(a>=0x1f801100&&a<0x1f801130){Tm&t=tm[a>>4&3]; int w=a&12; if(w==0)t.cnt=v&0xffff; else if(w==4){t.mode=v&0x3ff;t.cnt=0;t.rem=0;t.fired=false;} else t.tgt=v&0xffff; return;}
 if(a==0x1f801040){siotx(v);return;} if(a==0x1f801048){smode=v;return;} if(a==0x1f80104a){ if(v&0x10)sirq=false; if(v&0x40){sst=0;sirq=false;srxf=false;sirqat=0;v&=~0x40;} if(!(v&2)||((v^sctrl)&0x2002))sst=0; sctrl=v&~0x10; return;} if(a==0x1f80104e){sbaud=v;return;}
 if(a>=0x1f801800&&a<=0x1f801803){switch(a&3){case 0:cdidx=v&3;return;case 1:if(cdidx==0)cdcmd(v);return;case 2:if(cdidx==0)cdpar.push_back(v);else if(cdidx==1)cdie=v;return;case 3:if(cdidx==0){if(v&0x80){if(dfp>=dfn){dfp=0;if(cdmode_&0x20){dfn=2340;memcpy(dfifo,secbuf+12,2340);}else{dfn=2048;memcpy(dfifo,secbuf+24,2048);}}}else dfp=dfn=0;}else if(cdidx==1){cdif&=~(v&31);if(v&0x40)cdpar.clear();if(!cdif)cdlast=cyc;}return;}} }
static u8* mp(u32 a,u32&p){ p=a&0x1fffffff; if(p<0x800000)return ram+(p&0x1fffff); if(p>=0x1f800000&&p<0x1f800400)return scr+(p&1023); if(p>=0x1fc00000&&p<0x1fc80000)return bios+(p&0x7ffff); return 0; }
static u32 wait=0;
static u32 rd32(u32 a){u32 p;u8*m=mp(a,p); if(m){ if(p<0x800000)wait+=4; return *(u32*)m;} if(a==0xfffe0130)return biu; if(p>=0x1f000000&&p<0x1f800000)return 0xffffffff; return ioread(p,4);}
static u32 rd16(u32 a){u32 p;u8*m=mp(a,p); if(m){ if(p<0x800000)wait+=4; return *(u16*)m;} if(p>=0x1f000000&&p<0x1f800000)return 0xffff; return ioread(p,2)&0xffff;}
static u32 rd8(u32 a){u32 p;u8*m=mp(a,p); if(m){ if(p<0x800000)wait+=4; return *m;} if(p>=0x1f000000&&p<0x1f800000)return 0xff; return ioread(p,1)&0xff;}
static void wr32(u32 a,u32 v){ if(sr&0x10000)return; u32 p;u8*m=mp(a,p); if(m){if(p<0x1fc00000)*(u32*)m=v;return;} if(a==0xfffe0130){biu=v;return;} iowrite(p,v,4);}
static void wr16(u32 a,u32 v){ if(sr&0x10000)return; u32 p;u8*m=mp(a,p); if(m){if(p<0x1fc00000)*(u16*)m=v;return;} iowrite(p,v&0xffff,2);}
static void wr8(u32 a,u32 v){ if(sr&0x10000)return; u32 p;u8*m=mp(a,p); if(m){if(p<0x1fc00000)*m=v;return;} iowrite(p,v&0xff,1);}
static void exc(int c,u32 at,bool bd){ epc=bd?at-4:at; cause=(cause&0x300)|(c<<2)|(bd?0x80000000u:0); sr=(sr&~0x3fu)|((sr<<2)&0x3f); pc=(sr&0x400000)?0xbfc00180:0x80000080; npc=pc+4; nslot=false; ldr=32; }
static u64 gteready=0;
static int gtecyc(u32 op){switch(op&63){case 1:return 15;case 6:return 8;case 0xc:return 6;case 0x10:return 8;case 0x11:return 8;case 0x12:return 8;case 0x13:return 19;case 0x14:return 13;case 0x16:return 44;case 0x1b:return 17;case 0x1c:return 11;case 0x1e:return 14;case 0x20:return 30;case 0x28:return 5;case 0x29:return 8;case 0x2a:return 17;case 0x2d:return 5;case 0x2e:return 6;case 0x30:return 23;case 0x3d:return 5;case 0x3e:return 5;case 0x3f:return 39;}return 8;}
static u64 gteops[64]; static FILE*gtef;
// For `corners`: every screen corner's way from the GTE through registers and memory into the GPU's list, so that
// each polygon's corners can be logged as the GTE got them (vertex, matrix, address of the instruction).
static u32 vsrc[8]; struct Pv{u32 val,src,mat,pc,xy,z;}; static Pv sprov[3], cprov[32], mprov[0x80000]; static u32 lastm[11]; static u32 matid=0; static FILE*matf;
static void gtprov(u32 at,u32 o){ if(o!=1&&o!=0x30)return; u32 m[11]; for(int i=0;i<8;i++)m[i]=g.getcp2cr(at,i); for(int i=0;i<3;i++)m[8+i]=g.getcp2cr(at,24+i);
 if(memcmp(m,lastm,sizeof m)||!matid){memcpy(lastm,m,sizeof m);matid++; if(matf){u32 h[3]={matid,(u32)frameno,at};fwrite(h,4,3,matf);fwrite(m,4,11,matf);}}
 if(o==1){sprov[0]=sprov[1];sprov[1]=sprov[2];sprov[2]={0,vsrc[0],matid,at,g.m_cp2dr[0].d,g.m_cp2dr[1].d&0xffff};} else for(int i=0;i<3;i++)sprov[i]={0,vsrc[2*i],matid,at,g.m_cp2dr[2*i].d,g.m_cp2dr[2*i+1].d&0xffff}; }
static void gtdone(u32 at,u32 o){ if(o==1)sprov[2].val=g.getcp2dr(at,14); if(o==0x30)for(int i=0;i<3;i++)sprov[i].val=g.getcp2dr(at,12+i); }
static void gtelog(u32 at,u32 o){ static int lf[64]; static bool in=false; if(!in){in=true;for(int i=0;i<64;i++)lf[i]=-9;} if(lf[o]==frameno)return; lf[o]=frameno; fprintf(gtef,"%d %08x %02x",frameno,at,o); for(int i=0;i<32;i++)fprintf(gtef," %08x",(u32)g.getcp2cr(at,i)); fprintf(gtef,"\n"); } static u32 ictag[256];
static inline void sett(int t,u32 v){ if(ldr==t)ldr=32; r[t]=v; }
static Pv scprov[256]; static Pv* mpv(u32 a){u32 p=a&0x1fffffff; if(p<0x200000)return mprov+(p>>2); if(p>=0x1f800000&&p<0x1f800400)return scprov+((p&1023)>>2); return 0;}
static void cornerlog(u32 a,u32 n){ if(!cf||frameno<dumpfrom||!n)return; static u32 b[4096]; if(a+n*4>0x200000||n>1300)return; b[0]=n; for(u32 i=0;i<n;i++){u32 w=*(u32*)(ram+a+4*i);b[1+i]=w; Pv&p=mprov[(a>>2)+i]; bool ok=p.mat&&p.val==w; b[1+n+i]=ok?p.xy:0; b[1+2*n+i]=ok?p.z|p.mat<<16:0; b[1+3*n+i]=ok?(p.mat>>16)|(p.pc<<8):0;} fwrite(b,4,1+4*n,cf); }
static void step(){
 curpc=pc; slot=nslot; nslot=false; if((istat&imask))cause|=0x400; else cause&=~0x400u;
 if((sr&1)&&(sr&cause&0xff00)){ // take interrupts between instructions; a GTE op at EPC would be repeated by the handler's fix-up
  u32 p; u8*m=mp(pc,p); if(!(m&&((*(u32*)m)>>25)==0x25)){ int l=ldr; u32 lv=ldv; if(l<32)r[l]=lv; r[0]=0; exc(0,pc,slot); return; } }
 u32 p; u8*m=mp(pc,p); if(!m){fprintf(stderr,"bad pc %08x frame %d\n",pc,frameno);exit(2);} u32 op=*(u32*)m; cyc++; 
 if(p<0x800000){u32 ln=p>>4,ix=ln&255; if(ictag[ix]!=ln){ictag[ix]=ln;cyc+=7;}} else cyc+=20;
 u32 at=pc; pc=npc; npc=pc+4; int pl=ldr; u32 pv=ldv; ldr=32;
 #define APPLY if(pl<32&&pl)r[pl]=pv
 int s=op>>21&31,t=op>>16&31,d=op>>11&31,sh=op>>6&31; u32 im=op&0xffff; s32 si=(s16)im; u32 S=r[s],T=r[t];
 int wd=-1; u32 wv=0;
 #define BR(c) {nslot=true; if(c)npc=at+4+(si<<2);}
 switch(op>>26){
 case 0: switch(op&63){case 0:wd=d;wv=T<<sh;break;case 2:wd=d;wv=T>>sh;break;case 3:wd=d;wv=(s32)T>>sh;break;case 4:wd=d;wv=T<<(S&31);break;case 6:wd=d;wv=T>>(S&31);break;case 7:wd=d;wv=(s32)T>>(S&31);break;
  case 8:nslot=true;npc=S;break;case 9:nslot=true;npc=S;wd=d;wv=at+8;break;case 12:APPLY;r[0]=0;exc(8,at,slot);return;case 13:APPLY;r[0]=0;exc(9,at,slot);return;
  case 16:wd=d;wv=hi;break;case 17:hi=S;break;case 18:wd=d;wv=lo;break;case 19:lo=S;break;
  case 24:{s64 x=(s64)(s32)S*(s32)T;lo=x;hi=x>>32;cyc+=8;break;}case 25:{u64 x=(u64)S*T;lo=x;hi=x>>32;cyc+=8;break;}
  case 26:if(!T){lo=(s32)S>=0?~0u:1;hi=S;}else if(S==0x80000000u&&T==~0u){lo=S;hi=0;}else{lo=(s32)S/(s32)T;hi=(s32)S%(s32)T;}cyc+=34;break;case 27:if(!T){lo=~0u;hi=S;}else{lo=S/T;hi=S%T;}cyc+=34;break;
  case 32:case 33:wd=d;wv=S+T;break;case 34:case 35:wd=d;wv=S-T;break;case 36:wd=d;wv=S&T;break;case 37:wd=d;wv=S|T;break;case 38:wd=d;wv=S^T;break;case 39:wd=d;wv=~(S|T);break;case 42:wd=d;wv=(s32)S<(s32)T;break;case 43:wd=d;wv=S<T;break;default:fprintf(stderr,"op %08x at %08x\n",op,at);exit(3);}break;
 case 1:{bool c=((s32)S<0)^(t&1); if((t&0x1e)==0x10){wd=31;wv=at+8;} BR(c);break;}
 case 2:nslot=true;npc=(at&0xf0000000)|((op&0x3ffffff)<<2);break;case 3:nslot=true;npc=(at&0xf0000000)|((op&0x3ffffff)<<2);wd=31;wv=at+8;break;
 case 4:BR(S==T);break;case 5:BR(S!=T);break;case 6:BR((s32)S<=0);break;case 7:BR((s32)S>0);break;
 case 8:case 9:wd=t;wv=S+si;break;case 10:wd=t;wv=(s32)S<si;break;case 11:wd=t;wv=S<(u32)si;break;case 12:wd=t;wv=S&im;break;case 13:wd=t;wv=S|im;break;case 14:wd=t;wv=S^im;break;case 15:wd=t;wv=im<<16;break;
 case 16: if(s==0){u32 v=d==12?sr:d==13?cause:d==14?epc:d==15?2:d==8?badv:0; ldr=t;ldv=v;} else if(s==4){if(d==12)sr=T;else if(d==13)cause=(cause&~0x300u)|(T&0x300);} else if(s==16)sr=(sr&~15u)|((sr>>2)&15); break;
 case 18: if(op>>25&1){ if(gteready>cyc)cyc=gteready; gteready=cyc+gtecyc(op); gteops[op&63]++; if(gtef&&loaded)gtelog(at,op&63); if(cf&&loaded)gtprov(at,op&63); g.docop2(at,op&0x1ffffff); if(cf&&loaded)gtdone(at,op&63);} else { if(gteready>cyc)cyc=gteready; if(s==0){ldr=t;ldv=g.getcp2dr(at,d); if(d>=12&&d<16)cprov[t]=sprov[d==15?2:d-12];} else if(s==2){ldr=t;ldv=g.getcp2cr(at,d);} else if(s==4){g.setcp2dr(at,d,T);if(d<6)vsrc[d]=0x40000000|at&0xffffff;} else if(s==6)g.setcp2cr(at,d,T);} break;
 case 32:ldr=t;ldv=(s8)rd8(S+si);break;case 33:ldr=t;ldv=(s16)rd16(S+si);break;case 35:ldr=t;ldv=rd32(S+si); if(cf&&t){Pv*m=mpv(S+si); if(m&&m->mat&&m->val==ldv)cprov[t]=*m;} break;case 36:ldr=t;ldv=rd8(S+si);break;case 37:ldr=t;ldv=rd16(S+si);break;
 case 34:{u32 a=S+si,w=rd32(a&~3u),b=pl==t?pv:T; int k=(a&3)*8; ldr=t;ldv=(b&(0x00ffffffu>>k))|(w<<(24-k));break;}
 case 38:{u32 a=S+si,w=rd32(a&~3u),b=pl==t?pv:T; int k=(a&3)*8; ldr=t;ldv=k?((b&(0xffffffffu<<(32-k)))|(w>>k)):w;break;}
 case 40:wr8(S+si,T);break;case 41:wr16(S+si,T);break;case 43:wr32(S+si,T); if(cprov[t].mat&&cprov[t].val==T){Pv*q=mpv(S+si); if(q)*q=cprov[t];}break;
 case 42:{u32 a=S+si;int k=(a&3)*8;u32 w=rd32(a&~3u);wr32(a&~3u,(w&(k==24?0:0xffffff00u<<k))|(T>>(24-k)));break;}
 case 46:{u32 a=S+si;int k=(a&3)*8;u32 w=rd32(a&~3u);wr32(a&~3u,(w&(k?((1u<<k)-1):0))|(T<<k));break;}
 case 50:{ if(gteready>cyc)cyc=gteready; g.setcp2dr(at,t,rd32(S+si)); if(t<6)vsrc[t]=S+si; break;}case 58:{ if(gteready>cyc)cyc=gteready; {u32 q=g.getcp2dr(at,t);wr32(S+si,q); if(t>=12&&t<16){Pv*m=mpv(S+si); if(m)*m=sprov[t==15?2:t-12];}}break;}
 default:fprintf(stderr,"op %08x at %08x\n",op,at);exit(3);}
 if(pl<32&&pl&&pl!=ldr)r[pl]=pv; if(wd>0)r[wd]=wv; r[0]=0; if(ldr==0)ldr=32; cyc+=wait; wait=0;
}
int main(int c,char**v){ // psx BIOS EXE OUTDIR FRAMES [pad=frame:hex,...] [prims] [corners] [spu] [nopad] [from=frame] [cd=track01.bin tracks=lba,...,end]
 FILE*f=fopen(v[1],"rb"); fread(bios,1,sizeof bios,f); fclose(f); f=fopen(v[2],"rb"); static u8 exe[4<<20]; size_t n=fread(exe,1,sizeof exe,f); fclose(f); outdir=v[3]; maxframes=atoi(v[4]); flog=fopen((outdir+"/log.txt").c_str(),"w");
 for(int i=5;i<c;i++){ if(!strncmp(v[i],"pad=",4)){char*p=v[i]+4; while(*p){PadEv e; e.f=strtol(p,&p,10); p++; e.v=0xffff^(u16)strtol(p,&p,16); padev.push_back(e); if(*p==',')p++;}} if(!strcmp(v[i],"prims"))prims=true; if(!strcmp(v[i],"corners"))corners=true; if(!strcmp(v[i],"spu"))spuf=fopen((outdir+"/spu.log").c_str(),"wb"); if(!strcmp(v[i],"nopad"))pad_present=false; if(!strncmp(v[i],"cd=",3)){cdf=fopen(v[i]+3,"rb");cdlog=fopen((outdir+"/cd.log").c_str(),"w");} if(!strncmp(v[i],"tracks=",7)){char*p=v[i]+7;while(*p){trk[++ntrk]=strtoul(p,&p,10);if(*p==',')p++;} ntrk--;} if(!strncmp(v[i],"from=",5))dumpfrom=atoi(v[i]+5); }
 pc=0xbfc00000;npc=pc+4;sr=0x400000; u64 nextv=0,nextt=0; const u64 VB=680688; u64 lasttick=0; u64 limit=33868800ull*400;
 while(frameno<maxframes&&cyc<limit){
  if(!loaded&&pc==0x80030000){ u32 e=*(u32*)(exe+16),gp=*(u32*)(exe+20),ta=*(u32*)(exe+24),ts=*(u32*)(exe+28),sp=*(u32*)(exe+48); memcpy(ram+(ta&0x1fffff),exe+2048,std::min<size_t>(ts,n-2048)); memset(r,0,sizeof r); r[28]=gp;r[29]=r[30]=sp; r[4]=0; r[5]=0; pc=e;npc=pc+4;nslot=false;ldr=32;loaded=true; fprintf(stderr,"loaded at cycle %llu entry %08x\n",(unsigned long long)cyc,e); if(prims)gtef=fopen((outdir+"/gte.txt").c_str(),"w"); if(prims)pf=fopen((outdir+"/prims.bin").c_str(),"wb"); if(corners){cf=fopen((outdir+"/corners.bin").c_str(),"wb");matf=fopen((outdir+"/matrix.bin").c_str(),"wb");} }
  u32 lp=pc&0x1fffffff; if((lp==0xa0&&r[9]==0x3c)||(lp==0xb0&&r[9]==0x3d))fputc(r[4]&255,tty);
  step();
  if(dmacost){cyc+=dmacost;dmacost=0;}
  if(cyc-lasttick>=32){ticktimers(cyc-lasttick);lasttick=cyc; if(sirqat&&cyc>=sirqat){sirqat=0;sirq=true;if(sctrl&0x1000)irq(7);} cdtick(); if(cyc>=nextv){nextv+=VB;gpu::odd=!gpu::odd;irq(0);} }
 }
 fprintf(stderr,"\nend frame %d cycle %llu pc %08x\n",frameno,(unsigned long long)cyc,pc); f=fopen((outdir+"/vram.bin").c_str(),"wb");fwrite(vram,1,sizeof vram,f);fclose(f); f=fopen((outdir+"/ram.bin").c_str(),"wb");fwrite(ram,1,sizeof ram,f);fclose(f); f=fopen((outdir+"/spu.bin").c_str(),"wb");fwrite(spuram,1,sizeof spuram,f);fclose(f);
 for(int i=0;i<64;i++)if(gteops[i])fprintf(stderr,"gte %02x %llu\n",i,(unsigned long long)gteops[i]); return 0; }
