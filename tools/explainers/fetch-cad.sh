#!/usr/bin/env bash
# Download the open CAD the guides are rendered from into .cache/cad, at fixed commits. All of it is GPL v3, see README.md.
set -eu
cd "$(dirname "$0")/../.."
get() { # repo, commit, path in the repo, destination
  [ -s "$4" ] && return 0
  mkdir -p "$(dirname "$4")"
  echo "$1/$3"
  curl -fsSL -o "$4.part" "https://raw.githubusercontent.com/$1/$2/$3"
  mv "$4.part" "$4"
}
C=.cache/cad
SB=1572a42e6df5d2f0ddf04a2145be4dc9c3693723
ERCF=aa1e1c9cbf3d5f4104a77bf17d468486419d4613
get VoronDesign/Voron-2 7b32e405f0719881cca782500c822e01e3b16bf2 CAD/Voron_2.4r2_Assembly_STEP.zip $C/voron/a.zip
get VoronDesign/Voron-Stealthburner $SB CAD/Stealthburner_CW2.5_Assembly.step $C/sb/assembly.step
get VoronDesign/Voron-Stealthburner $SB CAD/Printheads/Stealthburner_Printhead_Dragon.step $C/sb/dragon.step
get VoronDesign/Voron-Tap 29e900094a0f094aad88493c76ec5a6d39f94812 CAD/VORON_Tap_R8.step $C/tap/tap.step
get Enraged-Rabbit-Community/ERCF_v2 $ERCF CAD/ERCF_V2_b14.zip $C/ercf/a.zip
K=Recommended_Options/ERF_Filament_Cutter/CAD
get Enraged-Rabbit-Community/ERCF_v2 $ERCF $K/Cutting_Arm.step $C/cutter/arm.step
get Enraged-Rabbit-Community/ERCF_v2 $ERCF $K/Knife_Holder.step $C/cutter/knife.step
get Enraged-Rabbit-Community/ERCF_v2 $ERCF $K/SB_Dragon_Cutting_Printhead_Front.step $C/cutter/front.step
get Enraged-Rabbit-Community/ERCF_v2 $ERCF $K/SB_Dragon_Cutting_Printhead_Back.step $C/cutter/back.step
get ArmoredTurtle/BoxTurtle 1fc4b19c7b252addc492e818803caa12c3cd38c0 CAD/Cad.zip $C/bt/a.zip
for z in voron ercf bt; do unzip -oq $C/$z/a.zip -d $C/$z; done
