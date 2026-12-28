// spu LOG SPURAM OUT.raw T0 SECS : render an SPU register log to 44.1 kHz stereo s16
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdint.h>
typedef int16_t s16; typedef int32_t s32; typedef uint16_t u16; typedef uint32_t u32; typedef uint8_t u8;
static u8 ram[1<<19]; static u16 rg[0x200]; static s16 rv[1<<18];
typedef struct{u32 addr,rep,cnt; s16 d[31]; int h1,h2,on,ph,env,ec; } V; static V vo[24];
static int clamp(int v){return v<-32768?-32768:v>32767?32767:v;}
static void block(V*v){ u8*b=ram+(v->addr&0x7fff0); int sh=b[0]&15,f=b[0]>>4&7,fl=b[1]; static const int A[5]={0,60,115,98,122},B[5]={0,0,-52,-55,-60}; if(f>4)f=4; if(sh>12)sh=9;
 v->d[0]=v->d[28];v->d[1]=v->d[29];v->d[2]=v->d[30];
 for(int i=0;i<28;i++){int n=b[2+i/2]>>(i&1?4:0)&15; int s=(s16)(n<<12)>>sh; s=clamp(s+((v->h1*A[f]+v->h2*B[f]+32)>>6)); v->h2=v->h1;v->h1=s; v->d[3+i]=s;}
 if(fl&4)v->rep=v->addr; if(fl&1){v->addr=v->rep; if(!(fl&2)){v->ph=0;v->env=0;}} else v->addr+=16; }
static s16 G[4][256];
static void gauss(void){ // interpolation kernel close to the chip's table: Gaussian-like, 4 taps, sum 0x7f80
 for(int i=0;i<256;i++){double s=0,w[4]; for(int k=0;k<4;k++){double x=(k-1)-(i+.5)/256.; double t=1-fabs(x)/2; double g=t<=0?0:exp(-1.31*x*x)*(t>0?1:0); w[k]=g; s+=g;} for(int k=0;k<4;k++)G[k][i]=(s16)lrint(w[k]/s*32640);} }
static void envstep(V*v,int o){ int a1=rg[o+4],a2=rg[o+5],rate,ex=0,dec=0; if(!v->ph)return; if(v->ph==1){rate=a1>>8&127;ex=a1>>15;} else if(v->ph==2){rate=(a1>>4&15)*4;ex=1;dec=1;} else if(v->ph==3){rate=a2>>6&127;ex=a2>>15;dec=a2>>14&1;} else {rate=(a2&31)*4;ex=a2>>5&1;dec=1;}
 if(v->ec>0){v->ec--;return;} int sh=rate>>2,st=dec?-8+(rate&3):7-(rate&3); int cy=1<<(sh>11?sh-11:0); st*=1<<(sh<11?11-sh:0); if(ex&&!dec&&v->env>0x6000)cy*=4; if(ex&&dec)st=(st*v->env)>>15; if(rate==127&&!dec&&0)return; v->ec=cy-1; v->env+=st; if(v->env<0)v->env=0; if(v->env>32767)v->env=32767;
 if(v->ph==1&&v->env==32767){v->ph=2;v->ec=0;} else if(v->ph==2&&v->env<=((a1&15)+1)*0x800){v->ph=3;v->ec=0;} else if(v->ph==4&&!v->env)v->ph=0; }
static u32 rb,rc; static s32 RD(int o){u32 n=(1<<18)-rb; return rv[rb+(rc+(u32)o+n*4)%n];} static void WR(int o,int v){u32 n=(1<<18)-rb; rv[rb+(rc+(u32)o+n*4)%n]=clamp(v);}
#define R(i) ((s16)rg[0x1c0/2*2/2+0xe0+(i)-0xe0+0])
static int R1(int i){return (s16)rg[(0xdc0-0xc00)/2+i];} static int RA(int i){return (int)rg[(0xdc0-0xc00)/2+i]*4;}
#define M(a,b) (((a)*(b))>>15)
static void reverb(int il,int ir,int*ol,int*orr){ int en=rg[0x1aa/2]>>7&1; int vi=R1(2),vc1=R1(3),vc2=R1(4),vc3=R1(5),vc4=R1(6),vw=R1(7),va1=R1(8),va2=R1(9); int L=M(R1(30),il),RR=M(R1(31),ir);
 int dA1=RA(0),dA2=RA(1),mLS=RA(10),mRS=RA(11),mLC1=RA(12),mRC1=RA(13),mLC2=RA(14),mRC2=RA(15),dLS=RA(16),dRS=RA(17),mLD=RA(18),mRD=RA(19),mLC3=RA(20),mRC3=RA(21),mLC4=RA(22),mRC4=RA(23),dLD=RA(24),dRD=RA(25),mLA1=RA(26),mRA1=RA(27),mLA2=RA(28),mRA2=RA(29);
#define IIR(d,s,in) {int p=RD(d-1); int x=clamp(M(vi,clamp((in)+M(vw,RD(s))-p))+p); if(en)WR(d,x);}
 IIR(mLS,dLS,L) IIR(mRS,dRS,RR) IIR(mLD,dRD,L) IIR(mRD,dLD,RR)
 int l=clamp(M(vc1,RD(mLC1))+M(vc2,RD(mLC2))+M(vc3,RD(mLC3))+M(vc4,RD(mLC4))),r=clamp(M(vc1,RD(mRC1))+M(vc2,RD(mRC2))+M(vc3,RD(mRC3))+M(vc4,RD(mRC4)));
#define AP(x,m,d,g) {int t=RD(m-d); x=clamp(x-M(g,t)); if(en)WR(m,x); x=clamp(M(g,x)+t);}
 AP(l,mLA1,dA1,va1) AP(r,mRA1,dA1,va1) AP(l,mLA2,dA2,va2) AP(r,mRA2,dA2,va2) *ol=M(l,(s16)rg[0x184/2]); *orr=M(r,(s16)rg[0x186/2]); rc++; rc%=(1<<18)-rb; }
static int vol(int v){return v&0x8000?0x3fff*2:(s16)(v<<1);}
int main(int c,char**a){ FILE*f=fopen(a[1],"rb"); fseek(f,0,2); long n=ftell(f)/12; rewind(f); u32*L=malloc(n*12); fread(L,12,n,f); fclose(f); f=fopen(a[2],"rb"); fread(ram,1,sizeof ram,f); fclose(f); gauss(); rb=1<<17;
 double t0=atof(a[4]),se=atof(a[5]); FILE*o=fopen(a[3],"wb"); long i=0; long N=(long)((t0+se)*44100); int rl=0,rr=0,pl=0,pr=0,al=0,ar=0; long peak=0;
 for(long s=0;s<N;s++){ double tc=s*768./256.; // cpu cycles >> 8
  while(i<n&&L[i*3]<=tc){ u32 ad=(L[i*3+1]&0xfff)-0xc00,v=L[i*3+2]&0xffff; if(L[i*3+1]&0x80000){((u32*)ram)[L[i*3+1]&0x1ffff]=L[i*3+2];i++;continue;} i++; if(ad>=0x400)continue; rg[ad/2]=v; if(ad==0x1a2){rb=v*4;if(rb>=1u<<18)rb=(1<<18)-1;rc=0;}
   if(ad==0x188||ad==0x18a)for(int b=0;b<16;b++)if(v>>b&1){int q=b+(ad==0x18a)*16;if(q<24){V*x=&vo[q];x->addr=rg[q*8+3]*8u;x->rep=x->addr;x->cnt=0;x->h1=x->h2=0;memset(x->d,0,sizeof x->d);x->ph=1;x->env=0;x->ec=0;x->on=1;block(x);x->cnt=0;}}
   if(ad==0x18c||ad==0x18e)for(int b=0;b<16;b++)if(v>>b&1){int q=b+(ad==0x18e)*16;if(q<24&&vo[q].ph){vo[q].ph=4;vo[q].ec=0;}} }
  int l=0,r=0,el=0,er=0; for(int q=0;q<24;q++){V*x=&vo[q]; if(!x->ph)continue; u32 k=x->cnt>>12,g=x->cnt>>4&255; s16*d=x->d+k; int y=(G[0][g]*d[0]+G[1][g]*d[1]+G[2][g]*d[2]+G[3][g]*d[3])>>15; y=(y*x->env)>>15; int p=(y*vol(rg[q*8]))>>15,z=(y*vol(rg[q*8+1]))>>15; l+=p;r+=z; if((q<16?rg[0x198/2]>>q:rg[0x19a/2]>>(q-16))&1){el+=p;er+=z;} envstep(x,q*8); u32 st=rg[q*8+2]; if(st>0x4000)st=0x4000; x->cnt+=st; while(x->cnt>>12>=28){x->cnt-=28<<12; block(x);} }
  al+=clamp(el);ar+=clamp(er); if(s&1){ int x,y; reverb(al/2,ar/2,&x,&y); pl=rl;pr=rr; rl=x;rr=y; al=ar=0; }
  int xl=s&1?(pl+rl)/2:rl,xr=s&1?(pr+rr)/2:rr; l=clamp(l+xl);r=clamp(r+xr); l=(l*vol(rg[0x180/2]))>>15; r=(r*vol(rg[0x182/2]))>>15; if(!(rg[0x1aa/2]&0x4000))l=r=0; if(abs(l)>peak)peak=abs(l); if(abs(r)>peak)peak=abs(r);
  if(s>=(long)(t0*44100)){ s16 w[2]={l,r}; fwrite(w,2,2,o);} }
 fclose(o); fprintf(stderr,"%ld samples, peak %ld\n",N,peak); }
