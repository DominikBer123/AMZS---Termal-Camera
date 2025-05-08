import serial
import time


class CameraCommunication:
    def __init__(self, port):
        self.ser = serial.Serial(
            port=port,
            baudrate=4800,
            bytesize=serial.SEVENBITS,
            parity=serial.PARITY_EVEN,
            stopbits=serial.STOPBITS_TWO
        )


    def SendData(self, String):
        ASCII_String1 = String.encode('ascii')
        ASCII_String2 = ascii(String)
        print("Podatek encode ASCII: " + str(ASCII_String1))
        print("Podatek funkcija ASCII: "+ str(ASCII_String2))
        self.ser.write(bytes(String, 'ascii'))
        self.ser.write(bytes(ASCII_String1))
        self.ser.write(ASCII_String1)

        #self.ser.write(bytes(String, 'ascii'))
        self.ser.write(bytes(ASCII_String1))    ## NEKIIII DEEEELLLAAAA
        #self.ser.write(ASCII_String1)

        #self.ser.write(bytes(ASCII_String2))
        #self.ser.write(ASCII_String2)

        output_ASCII = self.ser.readline()
        output = output_ASCII.decode('ascii')  # Remove whitespace and newline

        if output.strip() == "E32":
            print("Error E32: Data of more than 32 characters were received.")
        elif output.strip() == "E33":
            print("Error E33: Delimiter code error.")
        elif output.strip() == "E34":
            print("Error E34: Unacceptable command and/or data were input.")
        else:
            print("output: " + output)




if __name__ == "__main__":
    port = '/dev/ttyUSB0'  # Change to the actual serial port on your system.
    cam_comm = CameraCommunication(port=port)

    AlarmZgornjaMeja = 100
    AlaremSpodnaMeja = 0

    SeznamUkazovInicializacija = [
        "AF\r\n",
        "AR\r\n",
        "AS&S 100S   0S\r\n",
        "ES&0.30\r\n",
        "CE\r\n",
        "CS\r\n",
        "SR\r\n",
                    ]
    SeznamUkazovMeritve = [
        "AVRG\r\n",
        "MS\r\n",
        "NRML\r\n",
        "PEAK\r\n",
        "VLLY\r\n"
                    ]
    
    cam_comm.SendData(SeznamUkazovMeritve[0])
    time.sleep(1)
    cam_comm.SendData(SeznamUkazovInicializacija[3])
    time.sleep(1)
    cam_comm.SendData(SeznamUkazovInicializacija[5])

    while True:
        cam_comm.SendData("MS\r\n")
        time.sleep(1.5)
    
    print


    '''postopek reševanje:
    
    1. Ko priklopiš kamero moraš držat power on in record gumd, da ga nastaviš v MONITOR MODE. 
    2. Če uporabljaš linux prav tako preveri, da zaznaš device s uporabo ls /dev/ in poiščeš '/dev/ttyUSB0' ali kaj podobnega.
    3. Program nati poženemo s ustreznim ukazi. To naredimo s zbiranjem vrednosti, ki jih pošljemo'''





# moram narediti še za pečico 18x____rgeng0000.pdf 4181
    

