import { useId, useRef } from "react";
import { useSize } from "../useLayout";

// Hidden-line drawings of the spacecraft, solar deck up, pointing at nadir as the simulation
// assumes. They are fixed illustrations and do not move: attitude is not modelled until Phase 7.

const WIDTH = 1236;
const HEIGHT = 1384;

/** Large drawing for the Attitude view. */
export function SpacecraftModel() {
  const clip = useId();
  const box = useRef<HTMLDivElement>(null);
  const { width, height } = useSize(box);
  // Labels keep their size while the drawing scales
  const text = 11.5 / (Math.min(width / WIDTH, height / HEIGHT) || 1);
  return (
    <div className="model" ref={box}>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Spacecraft geometry, not live attitude"
      >
        <path d="M628.0 795.9L628.0 992.8" stroke="#9a9a9a" strokeWidth="1.2" />
        <circle cx="628.0" cy="992.8" r="2.6" fill="#9a9a9a" />
        <text x="639.0" y="996.8" textAnchor="start" fill="#9a9a9a" fontSize={text}>
          Nadir
        </text>
        <path
          d="M748.6 693.5L781.2 702.8L782.1 670.7L749.4 661.5Z"
          fill="#1c1d1d"
          stroke="#8a9294"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M797.9 692.5L781.2 702.8L782.1 670.7L798.9 660.6Z"
          fill="#1c1d1d"
          stroke="#8a9294"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M766.4 651.6L749.4 661.5L782.1 670.7L798.9 660.6Z"
          fill="#1c1d1d"
          stroke="#8a9294"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M595.5 878.1L950.3 894.9L595.8 938.5Z"
          fill="#2b2b2b"
          stroke="#8a9294"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M920.3 893.5L920.1 898.6M890.5 892.1L890.0 902.3M860.7 890.6L860.0 906.0M831.0 889.2L830.2 909.6M801.3 887.8L800.5 913.3M771.7 886.4L770.9 916.9M742.2 885.0L741.4 920.6M712.7 883.6L712.1 924.2M683.3 882.2L682.8 927.8M654.0 880.8L653.7 931.4M624.7 879.5L624.7 934.9"
          stroke="#747b7d"
          strokeWidth="0.5"
          opacity="0.6"
          fill="none"
        />
        <path
          d="M595.4 869.0L950.8 885.7L950.3 894.9L595.5 878.1Z"
          fill="#2b2b2b"
          stroke="#8a9294"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M950.8 885.7L1123.6 750.5L1122.8 758.9L950.3 894.9Z"
          fill="#2b2b2b"
          stroke="#8a9294"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M349.6 792.5L257.4 671.5L352.6 849.9Z"
          fill="#2b2b2b"
          stroke="#8a9294"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M264.4 680.6L264.7 685.1M271.5 690.0L272.1 699.0M278.7 699.4L279.6 713.1M286.1 709.1L287.2 727.4M293.5 718.9L295.0 741.9M301.1 728.9L302.8 756.6M308.9 739.0L310.8 771.5M316.7 749.3L318.9 786.7M324.7 759.8L327.1 802.2M332.9 770.5L335.5 817.8M341.2 781.4L344.0 833.7"
          stroke="#747b7d"
          strokeWidth="0.5"
          opacity="0.6"
          fill="none"
        />
        <path
          d="M349.2 783.8L256.9 663.5L257.4 671.5L349.6 792.5Z"
          fill="#2b2b2b"
          stroke="#8a9294"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M349.2 783.8L595.4 869.0L595.8 938.5L352.6 849.9Z"
          fill="#1e1e1e"
          stroke="#8a9294"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M358.7 792.0L361.6 849.7M368.4 795.4L371.2 853.2M378.1 798.8L380.8 856.7M387.9 802.2L390.5 860.2M397.7 805.6L400.2 863.7M407.6 809.0L410.0 867.3M417.5 812.5L419.8 870.8M427.5 815.9L429.7 874.4M437.6 819.4L439.7 878.0M447.7 822.9L449.6 881.7M457.8 826.4L459.7 885.3M468.0 830.0L469.8 889.0M478.3 833.5L480.0 892.7M488.6 837.1L490.2 896.4M499.0 840.7L500.4 900.1M509.4 844.4L510.8 903.8M519.9 848.0L521.2 907.6M530.5 851.7L531.6 911.4M541.1 855.4L542.1 915.2M551.8 859.1L552.7 919.1M562.5 862.8L563.3 922.9M573.4 866.6L574.0 926.8M584.2 870.3L584.7 930.7"
          stroke="#747b7d"
          strokeWidth="0.55"
          opacity="0.7"
          fill="none"
        />
        <path
          d="M349.5 795.1L595.2 880.9M350.0 806.2L595.3 892.5M350.6 817.2L595.3 904.1M351.2 828.2L595.4 915.7M351.8 839.2L595.5 927.2"
          stroke="#747b7d"
          strokeWidth="0.55"
          opacity="0.7"
          fill="none"
        />
        <path
          d="M349.2 783.8L595.4 869.0L950.8 885.7L1123.6 750.5L463.1 568.1L256.9 663.5Z"
          fill="#242425"
          stroke="#9aa3a5"
          strokeWidth="1"
        />
        <clipPath id={clip}>
          <path d="M349.2 783.8L595.4 869.0L950.8 885.7L1123.6 750.5L463.1 568.1L256.9 663.5Z" />
        </clipPath>
        <g clipPath={`url(#${clip})`}>
          <path
            d="M474.3 571.2L159.3 718.2M485.6 574.3L171.1 722.3M497.0 577.4L183.0 726.4M508.4 580.6L195.0 730.5M519.9 583.8L207.1 734.7M531.5 587.0L219.3 738.9M543.1 590.2L231.5 743.1M554.8 593.4L243.8 747.4M566.6 596.7L256.3 751.7M578.5 600.0L268.8 756.0M590.5 603.3L281.4 760.4M602.5 606.6L294.1 764.8M614.6 609.9L306.9 769.2M626.8 613.3L319.8 773.7M639.0 616.7L332.8 778.2M651.3 620.1L345.9 782.7M663.8 623.5L359.1 787.3M676.2 626.9L372.3 791.8M688.8 630.4L385.7 796.5M701.5 633.9L399.2 801.1M714.2 637.4L412.8 805.8M727.0 641.0L426.5 810.6M739.9 644.5L440.3 815.3M752.9 648.1L454.2 820.1M766.0 651.7L468.2 825.0M779.2 655.4L482.3 829.9M792.4 659.0L496.5 834.8M805.8 662.7L510.8 839.7M819.2 666.4L525.3 844.7M832.7 670.1L539.8 849.8M846.3 673.9L554.5 854.8M860.0 677.7L569.3 859.9M873.8 681.5L584.1 865.1M887.7 685.3L599.2 870.3M901.7 689.2L614.3 875.5M915.8 693.1L629.6 880.8M929.9 697.0L644.9 886.1M944.2 700.9L660.4 891.5M958.6 704.9L676.1 896.9M973.1 708.9L691.8 902.3M987.7 712.9L707.7 907.8M1002.3 717.0L723.7 913.4M1017.1 721.1L739.9 918.9M1032.0 725.2L756.2 924.6M1047.0 729.3L772.6 930.2M1062.1 733.5L789.1 936.0M1077.3 737.7L805.8 941.7M1092.6 741.9L822.7 947.6M1108.0 746.2L839.6 953.4"
            stroke="#8a9294"
            strokeWidth="0.5"
            opacity="0.5"
            fill="none"
          />
          <path
            d="M453.8 572.4L1116.0 756.4M444.5 576.7L1108.3 762.4M435.1 581.0L1100.5 768.5M425.7 585.4L1092.7 774.6M416.1 589.8L1084.8 780.8M406.5 594.3L1076.8 787.1M396.8 598.8L1068.7 793.4M387.0 603.3L1060.5 799.8M377.1 607.9L1052.3 806.3M367.1 612.5L1043.9 812.8M357.1 617.1L1035.5 819.4M346.9 621.8L1027.0 826.1M336.7 626.6L1018.4 832.8M326.3 631.4L1009.7 839.6M315.9 636.2L1000.9 846.5M305.4 641.0L992.0 853.5M294.8 646.0L983.0 860.5M284.1 650.9L974.0 867.6M273.3 655.9L964.8 874.8M262.4 661.0L955.5 882.0M251.4 666.1L946.1 889.4M240.2 671.2L936.6 896.8M229.0 676.4L927.0 904.3M217.7 681.6L917.3 911.9M206.3 686.9L907.5 919.6M194.8 692.2L897.6 927.4M183.1 697.6L887.6 935.2M171.4 703.1L877.4 943.2M159.5 708.6L867.1 951.2"
            stroke="#8a9294"
            strokeWidth="0.5"
            opacity="0.32"
            fill="none"
          />
        </g>
        <path
          d="M654.4 620.9L349.2 783.8M884.2 684.4L595.4 869.0"
          stroke="#a7b0b2"
          strokeWidth="1.2"
          opacity="1"
          fill="none"
        />
        <path
          d="M820.8 689.7L845.1 696.5L845.7 679.7L821.4 673.0Z"
          fill="#222323"
          stroke="#a7b0b2"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M870.4 680.5L845.1 696.5L845.7 679.7L871.1 664.0Z"
          fill="#222323"
          stroke="#a7b0b2"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M847.0 657.4L821.4 673.0L845.7 679.7L871.1 664.0Z"
          fill="#222323"
          stroke="#a7b0b2"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M450.1 824.1L474.7 832.6L474.2 814.3L449.5 805.9Z"
          fill="#222323"
          stroke="#a7b0b2"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M777.5 654.9L474.7 832.6L474.2 814.3L778.0 638.6Z"
          fill="#222323"
          stroke="#a7b0b2"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path
          d="M754.9 632.4L449.5 805.9L474.2 814.3L778.0 638.6Z"
          fill="#222323"
          stroke="#a7b0b2"
          strokeWidth="1"
          strokeLinejoin="round"
        />
        <path d="M462.1 820.2L320.3 902.2" stroke="#ededed" strokeWidth="1.2" />
        <circle cx="320.3" cy="902.2" r="2.6" fill="#ededed" />
        <text x="310.3" y="920.2" textAnchor="end" fill="#ededed" fontSize={text}>
          Velocity
        </text>
      </svg>
    </div>
  );
}

/** Small drawing for the Orbit view. */
export function SpacecraftThumbnail() {
  const clip = useId();
  return (
    <svg width="484" height="230" role="img" aria-label="Spacecraft geometry, not live attitude">
      <path
        d="M277.1 95.8L286.5 98.7L286.8 89.5L277.3 86.6Z"
        fill="#1c1d1d"
        stroke="#8a9294"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M291.4 95.5L286.5 98.7L286.8 89.5L291.7 86.3Z"
        fill="#1c1d1d"
        stroke="#8a9294"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M282.2 83.5L277.3 86.6L286.8 89.5L291.7 86.3Z"
        fill="#1c1d1d"
        stroke="#8a9294"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M232.6 154.2L335.4 159.5L232.7 171.4Z"
        fill="#2f2f2f"
        stroke="#8a9294"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M326.7 159.0L326.6 160.5M318.1 158.6L317.9 161.5M309.4 158.1L309.2 162.5M300.8 157.7L300.6 163.5M292.2 157.3L292.0 164.5M283.7 156.8L283.4 165.5M275.1 156.4L274.9 166.5M266.6 156.0L266.4 167.5M258.0 155.5L257.9 168.4M249.5 155.1L249.4 169.4M241.0 154.7L241.0 170.4"
        stroke="#747b7d"
        strokeWidth="0.4"
        opacity="0.6"
        fill="none"
      />
      <path
        d="M232.5 151.7L335.6 156.9L335.4 159.5L232.6 154.2Z"
        fill="#2f2f2f"
        stroke="#8a9294"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M335.6 156.9L385.9 114.8L385.7 117.2L335.4 159.5Z"
        fill="#2f2f2f"
        stroke="#8a9294"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M161.2 127.6L134.3 89.9L162.1 144.0Z"
        fill="#2f2f2f"
        stroke="#8a9294"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M136.3 92.8L136.4 94.0M138.4 95.7L138.6 98.2M140.5 98.6L140.8 102.5M142.6 101.6L143.0 106.9M144.8 104.7L145.3 111.3M147.1 107.8L147.6 115.7M149.3 111.0L149.9 120.3M151.6 114.2L152.3 124.9M153.9 117.5L154.7 129.5M156.3 120.8L157.1 134.3M158.7 124.2L159.6 139.1"
        stroke="#747b7d"
        strokeWidth="0.4"
        opacity="0.6"
        fill="none"
      />
      <path
        d="M161.1 125.2L134.1 87.6L134.3 89.9L161.2 127.6Z"
        fill="#2f2f2f"
        stroke="#8a9294"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M161.1 125.2L232.5 151.7L232.7 171.4L162.1 144.0Z"
        fill="#1e1e1e"
        stroke="#8a9294"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M163.9 127.6L164.8 144.0M166.7 128.6L167.5 145.1M169.5 129.7L170.3 146.2M172.3 130.7L173.1 147.2M175.2 131.8L176.0 148.3M178.0 132.9L178.8 149.4M180.9 133.9L181.6 150.5M183.8 135.0L184.5 151.7M186.7 136.1L187.4 152.8M189.7 137.2L190.3 153.9M192.6 138.3L193.2 155.0M195.6 139.4L196.1 156.2M198.6 140.5L199.1 157.3M201.6 141.6L202.1 158.4M204.6 142.7L205.0 159.6M207.6 143.9L208.0 160.8M210.7 145.0L211.0 161.9M213.7 146.1L214.1 163.1M216.8 147.3L217.1 164.3M219.9 148.4L220.2 165.5M223.0 149.6L223.3 166.7M226.2 150.8L226.4 167.9M229.3 151.9L229.5 169.1"
        stroke="#747b7d"
        strokeWidth="0.44000000000000006"
        opacity="0.7"
        fill="none"
      />
      <path
        d="M161.2 128.4L232.5 155.0M161.3 131.5L232.5 158.3M161.5 134.7L232.5 161.6M161.7 137.8L232.6 164.9M161.9 140.9L232.6 168.2"
        stroke="#747b7d"
        strokeWidth="0.44000000000000006"
        opacity="0.7"
        fill="none"
      />
      <path
        d="M161.1 125.2L232.5 151.7L335.6 156.9L385.9 114.8L194.0 57.7L134.1 87.6Z"
        fill="#1e1e1e"
        stroke="#9aa3a5"
        strokeWidth="0.8"
      />
      <clipPath id={clip}>
        <path d="M161.1 125.2L232.5 151.7L335.6 156.9L385.9 114.8L194.0 57.7L134.1 87.6Z" />
      </clipPath>
      <g clipPath={`url(#${clip})`}>
        <path
          d="M199.4 59.4L108.1 105.5M205.0 61.0L113.9 107.7M210.5 62.6L119.7 109.8M216.2 64.3L125.7 112.0M221.9 66.0L131.6 114.3M227.6 67.7L137.7 116.5M233.4 69.4L143.8 118.8M239.3 71.2L150.0 121.1M245.2 72.9L156.3 123.4M251.2 74.7L162.7 125.8M257.3 76.5L169.1 128.1M263.4 78.3L175.6 130.6M269.6 80.2L182.2 133.0M275.8 82.0L188.9 135.5M282.1 83.9L195.6 138.0M288.5 85.8L202.5 140.5M295.0 87.7L209.4 143.1M301.5 89.7L216.4 145.7M308.1 91.6L223.5 148.3M314.8 93.6L230.7 151.0M321.5 95.6L238.0 153.7M328.4 97.7L245.4 156.4M335.3 99.7L252.9 159.2M342.3 101.8L260.5 162.0M349.3 103.9L268.2 164.9M356.5 106.0L276.0 167.8M363.7 108.2L283.9 170.7M371.0 110.3L291.9 173.7M378.4 112.5L300.0 176.7"
          stroke="#8a9294"
          strokeWidth="0.4"
          opacity="0.5"
          fill="none"
        />
        <path
          d="M189.5 60.0L382.2 117.9M184.9 62.2L378.4 121.0M180.3 64.5L374.6 124.2M175.7 66.9L370.7 127.5M170.9 69.2L366.7 130.8M166.1 71.6L362.7 134.2M161.2 74.1L358.6 137.6M156.3 76.5L354.4 141.1M151.2 79.1L350.1 144.7M146.1 81.6L345.8 148.3M140.9 84.2L341.4 152.0M135.7 86.8L336.9 155.7M130.3 89.5L332.4 159.5M124.9 92.2L327.7 163.4M119.4 94.9L323.0 167.4M113.8 97.7L318.2 171.4M108.2 100.5L313.2 175.5"
          stroke="#8a9294"
          strokeWidth="0.4"
          opacity="0.32"
          fill="none"
        />
      </g>
      <path
        d="M249.7 74.3L161.1 125.2M316.5 94.1L232.5 151.7"
        stroke="#a7b0b2"
        strokeWidth="0.96"
        opacity="1"
        fill="none"
      />
      <path
        d="M298.1 95.8L305.1 97.9L305.3 93.1L298.2 91.0Z"
        fill="#222323"
        stroke="#a7b0b2"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M312.5 92.9L305.1 97.9L305.3 93.1L312.7 88.2Z"
        fill="#222323"
        stroke="#a7b0b2"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M305.7 86.1L298.2 91.0L305.3 93.1L312.7 88.2Z"
        fill="#222323"
        stroke="#a7b0b2"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M190.4 137.7L197.5 140.4L197.4 135.1L190.2 132.5Z"
        fill="#222323"
        stroke="#a7b0b2"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M285.5 84.9L197.5 140.4L197.4 135.1L285.6 80.2Z"
        fill="#222323"
        stroke="#a7b0b2"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <path
        d="M278.9 78.3L190.2 132.5L197.4 135.1L285.6 80.2Z"
        fill="#222323"
        stroke="#a7b0b2"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
    </svg>
  );
}
