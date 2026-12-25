export type TourRow = Record<string, any>;
export type TourPort = (req: TourRow, code: string) => Promise<TourRow>;
