/** Marca do portfólio do Gabriel, redesenhada em vetor a partir da imagem que ele forneceu. */
export function MarcaResende({ altura = 18 }: { altura?: number }) {
  return (
    <svg
      viewBox="198 277 1197 602"
      height={altura}
      width={(altura * 1197) / 602}
      fill="currentColor"
      aria-hidden="true"
      focusable="false"
      data-marca="resende"
    >
      <path d="M198 277H1394V641H1391L1312 482C1272 402 1210 360 1125 360H198Z" />
      <path d="M198 488H1128C1186 488 1229 532 1229 593H198Z" />
      <path d="M198 701H735V778H198Z" />
      <path d="M798 657H1341C1323 787 1212 879 1072 879C940 879 822 787 798 657Z" />
    </svg>
  );
}
