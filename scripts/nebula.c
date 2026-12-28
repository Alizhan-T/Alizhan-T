/* Volumetric nebula: emission, dust absorption and star light through 3D noise.
 * gcc -O3 -march=native -ffast-math -fopenmp -shared -fPIC nebula.c -o nebula.so -lm */
#include <math.h>
#include <stdint.h>
static inline uint32_t h3(int x,int y,int z){uint32_t h=x*374761393u+y*668265263u+z*2147483647u*0+z*1274126177u;h=(h^(h>>13))*1274126177u;return h^(h>>16);}
static inline float g(uint32_t h,float x,float y,float z){h&=15;float u=h<8?x:y,v=h<4?y:(h==12||h==14)?x:z;return((h&1)?-u:u)+((h&2)?-v:v);}
static inline float fade(float t){return t*t*t*(t*(t*6-15)+10);}
static inline float mixf(float a,float b,float t){return a+(b-a)*t;}
static float noise(float x,float y,float z){
  int X=(int)floorf(x),Y=(int)floorf(y),Z=(int)floorf(z);x-=X;y-=Y;z-=Z;float u=fade(x),v=fade(y),w=fade(z);
  return mixf(mixf(mixf(g(h3(X,Y,Z),x,y,z),g(h3(X+1,Y,Z),x-1,y,z),u),mixf(g(h3(X,Y+1,Z),x,y-1,z),g(h3(X+1,Y+1,Z),x-1,y-1,z),u),v),
              mixf(mixf(g(h3(X,Y,Z+1),x,y,z-1),g(h3(X+1,Y,Z+1),x-1,y,z-1),u),mixf(g(h3(X,Y+1,Z+1),x,y-1,z-1),g(h3(X+1,Y+1,Z+1),x-1,y-1,z-1),u),v),w);}
float fbm(float x,float y,float z,int o){float s=0,a=.5;for(int i=0;i<o;i++){s+=a*noise(x,y,z);float t=x;x=2.02f*(.8f*x+.6f*y)+3.1f;y=2.02f*(-.6f*t+.8f*y)+1.7f;z=2.02f*z+5.3f;a*=.52f;}return s;}
static float ridge(float x,float y,float z,int o){float s=0,a=.5,p=1;for(int i=0;i<o;i++){float n=1-fabsf(noise(x,y,z))*1.9f;n*=n;s+=a*n*p;p=n;float t=x;x=2.05f*(.8f*x+.6f*y)+1.3f;y=2.05f*(-.6f*t+.8f*y)+4.1f;z=2.05f*z+2.2f;a*=.5f;}return s;}
static inline float ss(float a,float b,float x){x=(x-a)/(b-a);x=x<0?0:x>1?1:x;return x*x*(3-2*x);}
void fbm_arr(const float*p,float*out,int n,int o){
  #pragma omp parallel for
  for(int i=0;i<n;i++)out[i]=fbm(p[3*i],p[3*i+1],p[3*i+2],o);}
/* density; also returns hue selector */
static float dens(float x,float y,float z,int oct,float seed,float cover,float*hue){
  float wx=fbm(x*.55f+seed,y*.55f,z*.55f,3),wy=fbm(x*.55f+7.7f,y*.55f+seed,z*.55f,3);
  float qx=x+1.5f*wx,qy=y+1.1f*wy;
  float band=expf(-powf((y-.16f*x+.55f*wx)/.95f,2));              /* a tilted river of gas */
  float n=fbm(qx*.9f+seed,qy*1.15f,z*.9f,oct)*1.15f+.40f*ridge(qx*1.25f,qy*1.6f+seed,z*1.1f,oct-1);
  if(hue)*hue=.5f+1.3f*fbm(qx*.33f+3,qy*.4f,seed+z*.3f,3);
  float d=ss(.24f,.74f,n+cover*band-.20f);return d*d*1.5f;}
/* view: x in [-xr,xr], y up; lights: n*(x,y,z,power,r,g,b); pal: 3 rgb gas colours; out rgba, a=coverage */
void nebula(float*out,int W,int H,float xr,float y0,float seed,float cover,float absorb,int steps,const float*L,int nl,const float*pal,float amb){
  float dx=2*xr/W,dz=1.7f/steps;
  #pragma omp parallel for schedule(dynamic,4)
  for(int j=0;j<H;j++)for(int i=0;i<W;i++){
    float x=-xr+(i+.5f)*dx,y=y0-(j+.5f)*dx,T=1,c[3]={0,0,0};
    float jit=(h3(i,j,7)&1023)/1023.f;
    for(int s=0;s<steps&&T>.02f;s++){
      float z=-.85f+(s+jit)*dz,hue,d=dens(x,y,z,7,seed,cover,&hue);
      if(d<.004f)continue;
      float li[3]={amb,amb,amb};
      for(int k=0;k<nl;k++){const float*l=L+7*k;float ax=l[0]-x,ay=l[1]-y,az=l[2]-z,r2=ax*ax+ay*ay+az*az;
        float q=dens(x+ax*.22f,y+ay*.22f,z+az*.22f,4,seed,cover,0)+dens(x+ax*.5f,y+ay*.5f,z+az*.5f,3,seed,cover,0);
        float I=l[3]/(r2+.10f)*expf(-q*1.9f);for(int m=0;m<3;m++)li[m]+=I*l[4+m];}
      float a=1-expf(-d*absorb*dz);hue=hue<0?0:hue>1?1:hue;
      for(int m=0;m<3;m++){float p=hue<.5f?mixf(pal[m],pal[3+m],hue*2):mixf(pal[3+m],pal[6+m],hue*2-1);c[m]+=T*a*p*li[m];}
      T*=1-a;}
    float*o=out+4*(j*W+i);o[0]=c[0];o[1]=c[1];o[2]=c[2];o[3]=1-T;}}
