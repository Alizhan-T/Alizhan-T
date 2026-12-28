/* Photon paths around a Schwarzschild black hole (rs = 1).
 * For every ray: up to 3 crossings of the disc plane (r, phi, g-factor) and the escape direction. */
#include <math.h>
#define MAXC 3
/* out per ray: MAXC*3 floats (r,phi,g; r=0 if none), dir xyz, captured flag, closest approach => 14 floats */
void trace(float*out,int W,int H,double cx,double cy,double unit,double dist,double incl,double roll,double rin,double rout){
  double si=sin(incl),ci=cos(incl),cr=cos(roll),sr=sin(roll);
  double C[3]={0,-dist*si,dist*ci};                       /* camera; disc lies in z=0 */
  double F[3]={0,si,-ci},R[3]={1,0,0},U[3]={0,ci,si};
  #pragma omp parallel for schedule(dynamic,4)
  for(int j=0;j<H;j++)for(int i=0;i<W;i++){
    double sx=(i+.5-cx)/unit,sy=-(j+.5-cy)/unit,x=sx*cr-sy*sr,y=sx*sr+sy*cr;
    float*o=out+14*((long)j*W+i);for(int k=0;k<14;k++)o[k]=0;
    double p[3],v[3],n=0;for(int m=0;m<3;m++){v[m]=F[m]*dist+R[m]*x+U[m]*y;n+=v[m]*v[m];p[m]=C[m];}n=sqrt(n);for(int m=0;m<3;m++)v[m]/=n;
    double hx=p[1]*v[2]-p[2]*v[1],hy=p[2]*v[0]-p[0]*v[2],hz=p[0]*v[1]-p[1]*v[0],h2=hx*hx+hy*hy+hz*hz;
    int c=0,cap=0;double rmin=1e9;
    for(int s=0;s<4000;s++){
      double r2=p[0]*p[0]+p[1]*p[1]+p[2]*p[2],r=sqrt(r2);if(r<rmin)rmin=r;
      if(r<1.0){cap=1;break;}
      if(r>dist*1.6&&p[0]*v[0]+p[1]*v[1]+p[2]*v[2]>0)break;
      double dt=.018*r+.004*r2;if(dt>.6)dt=.6;
      double q[3],a=-1.5*h2/(r2*r2*r),w[3];               /* velocity Verlet on a = -3/2 h^2 r / r^5 */
      for(int m=0;m<3;m++){w[m]=v[m]+.5*dt*a*p[m];q[m]=p[m]+dt*w[m];}
      double qq=q[0]*q[0]+q[1]*q[1]+q[2]*q[2],b=-1.5*h2/(qq*qq*sqrt(qq));
      if(p[2]*q[2]<0&&c<MAXC){double t=p[2]/(p[2]-q[2]),X=p[0]+t*(q[0]-p[0]),Y=p[1]+t*(q[1]-p[1]),rr=sqrt(X*X+Y*Y);
        if(rr>rin&&rr<rout){double ph=atan2(Y,X),be=sqrt(.5/(rr-1)),vn=sqrt(w[0]*w[0]+w[1]*w[1]+w[2]*w[2]);
          double cosv=-(-sin(ph)*w[0]+cos(ph)*w[1])/vn;   /* toward the camera */
          o[3*c]=rr;o[3*c+1]=ph;o[3*c+2]=sqrt(1-1/rr)*sqrt(1-be*be)/(1-be*cosv);c++;}}
      for(int m=0;m<3;m++){v[m]=w[m]+.5*dt*b*q[m];p[m]=q[m];}}
    n=sqrt(v[0]*v[0]+v[1]*v[1]+v[2]*v[2]);
    /* escape direction back in screen axes */
    double dx=v[0]/n,du=(v[1]*U[1]+v[2]*U[2])/n,df=(v[1]*F[1]+v[2]*F[2])/n;
    o[9]=dx*cr+du*sr;o[10]=-dx*sr+du*cr;o[11]=df;o[12]=cap;o[13]=rmin;}}
